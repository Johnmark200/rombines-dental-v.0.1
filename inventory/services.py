"""
inventory.services
------------------
Transactional business logic, concurrency control, and integration safeguards
between Dental Treatment Records and the Inventory Management module.
"""

from decimal import Decimal
from django.db import transaction
from django.core.exceptions import ValidationError
from django.utils import timezone
from audit.models import log_activity
from .models import InventoryItem, SupplyConsumption, StockTransaction, TreatmentSupplyTemplate


class InsufficientStockError(Exception):
    def __init__(self, item_name, requested, available):
        self.item_name = item_name
        self.requested = requested
        self.available = available
        super().__init__(
            f"Insufficient stock for '{item_name}': requested {requested}, but only {available} available in clinic inventory."
        )


class DuplicateSubmissionError(Exception):
    def __init__(self, idempotency_key):
        self.idempotency_key = idempotency_key
        super().__init__(f"Transaction with key '{idempotency_key}' has already been processed.")


def get_predefined_supplies_for_record_type(record_type):
    """
    Returns predefined supply template items for a given treatment type (Option B).
    """
    templates = TreatmentSupplyTemplate.objects.filter(
        record_type=record_type,
        item__is_active=True
    ).select_related('item', 'item__category')

    return [
        {
            'item_id': t.item.id,
            'name': t.item.name,
            'sku': t.item.sku,
            'category': t.item.category.name,
            'unit': t.item.unit,
            'current_stock': t.item.current_stock,
            'stock_status': t.item.stock_status,
            'default_quantity': t.default_quantity,
            'notes': t.notes
        }
        for t in templates
    ]


@transaction.atomic
def record_dental_treatment_supplies(dental_record, supplies_list, user, idempotency_key=None, request=None):
    """
    Safely records actual supply consumption for a dental treatment record.
    
    Safeguards:
    1. Idempotency: prevents duplicate stock deductions on form resubmission or retry.
    2. Atomic transaction: all supply deductions and records succeed together or none do.
    3. Concurrency locking (select_for_update): prevents negative stock from simultaneous checkouts.
    4. Input validation: positive integer quantities only; rejects inactive or missing items.
    5. Traceable audit trail: creates SupplyConsumption and StockTransaction ledger entries.
    """
    if not supplies_list:
        return []

    # 1. Idempotency safeguard: check if this key was already processed
    if idempotency_key:
        existing_consumptions = SupplyConsumption.objects.filter(
            idempotency_key=idempotency_key,
            dental_record=dental_record
        )
        if existing_consumptions.exists():
            return list(existing_consumptions)

    consumptions_to_create = []
    transactions_to_create = []
    items_to_update = []
    summary_items = []

    # Consolidate duplicate items in the submission payload
    aggregated_requests = {}
    for entry in supplies_list:
        item_id = int(entry.get('item_id'))
        qty = int(entry.get('quantity', 0))
        if qty <= 0:
            continue
        aggregated_requests[item_id] = aggregated_requests.get(item_id, 0) + qty

    if not aggregated_requests:
        return []

    # Sort item IDs to ensure deterministic lock acquisition order (prevents deadlocks)
    sorted_item_ids = sorted(aggregated_requests.keys())

    # Fetch items with row-level locks
    items_by_id = {
        item.id: item
        for item in InventoryItem.objects.select_for_update().filter(id__in=sorted_item_ids)
    }

    # Validate existence, active status, and sufficient stock
    for item_id in sorted_item_ids:
        requested_qty = aggregated_requests[item_id]
        item = items_by_id.get(item_id)
        if not item:
            raise ValidationError(f"Inventory item ID {item_id} does not exist.")
        if not item.is_active:
            raise ValidationError(f"Inventory supply '{item.name}' is currently discontinued/inactive.")

        if item.current_stock < requested_qty:
            raise InsufficientStockError(
                item_name=item.name,
                requested=requested_qty,
                available=item.current_stock
            )

    # Perform stock deductions
    for item_id in sorted_item_ids:
        requested_qty = aggregated_requests[item_id]
        item = items_by_id[item_id]

        new_stock = item.current_stock - requested_qty
        item.current_stock = new_stock
        item.save(update_fields=['current_stock', 'updated_at'])

        consumption = SupplyConsumption.objects.create(
            dental_record=dental_record,
            item=item,
            quantity=requested_qty,
            recorded_by=user,
            idempotency_key=idempotency_key
        )
        consumptions_to_create.append(consumption)

        StockTransaction.objects.create(
            item=item,
            quantity_delta=-requested_qty,
            resulting_stock=new_stock,
            transaction_type=StockTransaction.TYPE_USAGE,
            dental_record=dental_record,
            performed_by=user,
            notes=f"Used in clinical record #{dental_record.id} ({dental_record.title}) for patient {dental_record.patient.email}"
        )

        summary_items.append(f"{item.name} x{requested_qty}")

    # Audit logging
    log_activity(
        'SUPPLY_CONSUMPTION_RECORDED',
        user=user,
        entity_type='DentalRecord',
        entity_id=str(dental_record.id),
        details=f"Deducted supplies for Record #{dental_record.id}: {', '.join(summary_items)}",
        request=request
    )

    return consumptions_to_create


@transaction.atomic
def reverse_dental_treatment_supplies(dental_record, user, reason="Clinical treatment cancellation or correction", request=None):
    """
    Reverses all active supply deductions for a given treatment record.
    Used when a dental procedure is cancelled or corrected.
    """
    active_consumptions = SupplyConsumption.objects.filter(
        dental_record=dental_record,
        is_reversed=False
    ).select_related('item')

    if not active_consumptions.exists():
        return 0

    reversed_count = 0
    reversed_items = []

    # Sort items for deadlock-free locking
    item_ids = sorted({c.item_id for c in active_consumptions})
    items_by_id = {
        item.id: item
        for item in InventoryItem.objects.select_for_update().filter(id__in=item_ids)
    }

    for c in active_consumptions:
        item = items_by_id[c.item_id]
        new_stock = item.current_stock + c.quantity
        item.current_stock = new_stock
        item.save(update_fields=['current_stock', 'updated_at'])

        c.is_reversed = True
        c.save(update_fields=['is_reversed'])

        StockTransaction.objects.create(
            item=item,
            quantity_delta=+c.quantity,
            resulting_stock=new_stock,
            transaction_type=StockTransaction.TYPE_REVERSAL,
            dental_record=dental_record,
            performed_by=user,
            notes=f"Reversed consumption #{c.id} from Record #{dental_record.id}: {reason}"
        )
        reversed_items.append(f"{item.name} (+{c.quantity})")
        reversed_count += 1

    log_activity(
        'SUPPLY_CONSUMPTION_REVERSED',
        user=user,
        entity_type='DentalRecord',
        entity_id=str(dental_record.id),
        details=f"Reversed supplies for Record #{dental_record.id}: {', '.join(reversed_items)} - Reason: {reason}",
        request=request
    )

    return reversed_count


@transaction.atomic
def restock_or_adjust_inventory(item_id, quantity_change, transaction_type, user, notes="", request=None):
    """
    Manually restock or adjust stock levels for a supply item.
    Available to Admin and Staff roles.
    """
    if quantity_change == 0:
        raise ValidationError("Quantity change cannot be zero.")

    item = InventoryItem.objects.select_for_update().get(id=item_id)
    new_stock = item.current_stock + quantity_change

    if new_stock < 0:
        raise ValidationError(f"Adjustment would result in negative stock ({new_stock}). Operation aborted.")

    item.current_stock = new_stock
    item.save(update_fields=['current_stock', 'updated_at'])

    StockTransaction.objects.create(
        item=item,
        quantity_delta=quantity_change,
        resulting_stock=new_stock,
        transaction_type=transaction_type,
        performed_by=user,
        notes=notes
    )

    log_activity(
        'INVENTORY_RESTOCK_ADJUSTMENT',
        user=user,
        entity_type='InventoryItem',
        entity_id=str(item.id),
        details=f"{transaction_type} of {item.name}: {'+' if quantity_change > 0 else ''}{quantity_change} (New balance: {new_stock})",
        request=request
    )

    return item
