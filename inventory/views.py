import json
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import render, get_object_or_404, redirect
from django.views.decorators.http import require_POST
from django.db.models import Q, Count

from .models import ItemCategory, InventoryItem, TreatmentSupplyTemplate, SupplyConsumption, StockTransaction
from .services import (
    get_predefined_supplies_for_record_type,
    restock_or_adjust_inventory
)
from accounts.decorators import role_required, admin_required


@login_required
def inventory_dashboard(request):
    """
    Central Inventory & Supply Management Dashboard.
    Access restricted: Admin, Staff, and Dentist. Patients are strictly denied.
    """
    user = request.user
    if user.is_patient:
        return HttpResponseForbidden("Access Denied: Patients cannot access clinical inventory records.")

    query = request.GET.get('q', '').strip()
    category_id = request.GET.get('category', '').strip()
    stock_filter = request.GET.get('status', '').strip()

    items = InventoryItem.objects.filter(is_active=True).select_related('category')
    categories = ItemCategory.objects.all()

    if category_id:
        items = items.filter(category_id=category_id)

    if query:
        items = items.filter(
            Q(name__icontains=query) |
            Q(sku__icontains=query) |
            Q(category__name__icontains=query)
        )

    all_active_items = InventoryItem.objects.filter(is_active=True)
    out_of_stock_count = sum(1 for i in all_active_items if i.is_out_of_stock)
    low_stock_count = sum(1 for i in all_active_items if i.is_low_stock)
    in_stock_count = sum(1 for i in all_active_items if not i.is_low_stock and not i.is_out_of_stock)

    if stock_filter == 'low':
        items = [i for i in items if i.is_low_stock]
    elif stock_filter == 'out':
        items = [i for i in items if i.is_out_of_stock]
    elif stock_filter == 'ok':
        items = [i for i in items if not i.is_low_stock and not i.is_out_of_stock]

    # Recent supply movements for audit traceability
    recent_transactions = StockTransaction.objects.select_related(
        'item', 'dental_record', 'performed_by'
    ).order_by('-created_at')[:30]

    stats = {
        'total_items': all_active_items.count(),
        'in_stock': in_stock_count,
        'low_stock': low_stock_count,
        'out_of_stock': out_of_stock_count,
    }

    return render(request, 'inventory/dashboard.html', {
        'items': items,
        'all_items': all_active_items,
        'categories': categories,
        'recent_transactions': recent_transactions,
        'stats': stats,
        'query': query,
        'selected_category': category_id,
        'selected_status': stock_filter,
    })


@login_required
def api_get_treatment_templates(request, record_type):
    """
    Returns predefined supply template items for a treatment type (Option B).
    Enables dentist/staff to preview and adjust quantities before saving.
    """
    if request.user.is_patient:
        return JsonResponse({'status': 'error', 'message': 'Access denied.'}, status=403)

    supplies = get_predefined_supplies_for_record_type(record_type)
    return JsonResponse({
        'status': 'ok',
        'record_type': record_type,
        'supplies': supplies
    })


@login_required
def api_search_supplies(request):
    """
    Autocomplete/dropdown search of available supplies for the clinical record modal.
    """
    if request.user.is_patient:
        return JsonResponse({'status': 'error', 'message': 'Access denied.'}, status=403)

    query = request.GET.get('q', '').strip()
    items = InventoryItem.objects.filter(is_active=True).select_related('category')
    if query:
        items = items.filter(Q(name__icontains=query) | Q(sku__icontains=query))

    items_data = [
        {
            'id': item.id,
            'sku': item.sku,
            'name': item.name,
            'category': item.category.name,
            'unit': item.unit,
            'current_stock': item.current_stock,
            'stock_status': item.stock_status,
            'stock_status_display': item.stock_status_display
        }
        for item in items[:50]
    ]

    return JsonResponse({'status': 'ok', 'items': items_data})


@role_required(['admin', 'staff'])
@require_POST
def api_restock_adjust(request):
    """
    Restock or adjust stock level for an inventory supply.
    Restricted to Admin and Staff roles.
    """
    try:
        data = json.loads(request.body)
    except Exception:
        data = request.POST

    item_id = data.get('item_id')
    try:
        quantity = int(data.get('quantity', 0))
    except (ValueError, TypeError):
        return JsonResponse({'status': 'error', 'message': 'Quantity must be a valid whole number.'}, status=400)

    action_type = data.get('action_type', StockTransaction.TYPE_RESTOCK)
    notes = str(data.get('notes', '')).strip()[:500]

    if not item_id or not str(item_id).isdigit():
        return JsonResponse({'status': 'error', 'message': 'A valid supply item ID is required.'}, status=400)

    if quantity == 0 or abs(quantity) > 10000:
        return JsonResponse({
            'status': 'error',
            'message': 'Quantity must be a non-zero integer between -10,000 and 10,000.'
        }, status=400)

    if action_type not in [StockTransaction.TYPE_RESTOCK, StockTransaction.TYPE_ADJUSTMENT]:
        action_type = StockTransaction.TYPE_RESTOCK

    if action_type == StockTransaction.TYPE_RESTOCK and quantity < 0:
        return JsonResponse({'status': 'error', 'message': 'Restock quantity must be positive.'}, status=400)

    delta = quantity

    try:
        updated_item = restock_or_adjust_inventory(
            item_id=int(item_id),
            quantity_change=delta,
            transaction_type=action_type,
            user=request.user,
            notes=notes,
            request=request
        )
        return JsonResponse({
            'status': 'ok',
            'message': f"Successfully updated stock for '{updated_item.name}'. New balance: {updated_item.current_stock} {updated_item.unit}.",
            'item': {
                'id': updated_item.id,
                'name': updated_item.name,
                'current_stock': updated_item.current_stock,
                'stock_status': updated_item.stock_status
            }
        })
    except ValueError as e:
        return JsonResponse({'status': 'error', 'message': str(e)}, status=400)
    except Exception:
        return JsonResponse({
            'status': 'error',
            'message': 'Unable to process stock adjustment. Please verify item availability and quantity.'
        }, status=400)
