from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator
from django.utils.text import slugify


class ItemCategory(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Item Category'
        verbose_name_plural = 'Item Categories'
        ordering = ['name']

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class InventoryItem(models.Model):
    category = models.ForeignKey(
        ItemCategory,
        on_delete=models.CASCADE,
        related_name='items'
    )
    sku = models.CharField(max_length=50, unique=True, db_index=True, help_text="Item Code / SKU")
    name = models.CharField(max_length=200, help_text="Brand or common name of the supply")
    unit = models.CharField(max_length=50, default='piece', help_text="Unit of measure (e.g. piece, cartridge, box, pair, kit)")
    current_stock = models.IntegerField(
        default=0,
        validators=[MinValueValidator(0)],
        help_text="Current available stock balance"
    )
    reorder_threshold = models.IntegerField(
        default=10,
        validators=[MinValueValidator(0)],
        help_text="Minimum stock level triggering a low-stock alert"
    )
    unit_cost = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, help_text="Cost per unit in PHP")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['category__name', 'name']
        verbose_name = 'Inventory Item'
        verbose_name_plural = 'Inventory Items'

    def __str__(self):
        return f"{self.name} ({self.sku}) - Stock: {self.current_stock} {self.unit}"

    @property
    def is_out_of_stock(self):
        return self.current_stock <= 0

    @property
    def is_low_stock(self):
        return 0 < self.current_stock <= self.reorder_threshold

    @property
    def stock_status(self):
        if self.is_out_of_stock:
            return 'out_of_stock'
        elif self.is_low_stock:
            return 'low_stock'
        return 'in_stock'

    @property
    def stock_status_display(self):
        if self.is_out_of_stock:
            return 'Out of Stock'
        elif self.is_low_stock:
            return 'Low Stock'
        return 'In Stock'


class TreatmentSupplyTemplate(models.Model):
    """
    Predefined supply recipe for dental treatment types (Option B workflow).
    When an authorized user authors a clinical treatment record, these supplies
    are automatically suggested for review and usage adjustment.
    """
    TYPE_CONSULTATION = 'consultation'
    TYPE_PROCEDURE = 'procedure'
    TYPE_CLEANING = 'cleaning'
    TYPE_RESTORATION = 'restoration'
    TYPE_EMERGENCY = 'emergency'

    PROCEDURE_CHOICES = (
        (TYPE_CONSULTATION, 'Clinical Consultation & Examination'),
        (TYPE_PROCEDURE, 'Dental Procedure / Surgical Extraction'),
        (TYPE_CLEANING, 'Oral Prophylaxis / Cleaning'),
        (TYPE_RESTORATION, 'Restoration / Filling / Crown'),
        (TYPE_EMERGENCY, 'Emergency Dental Care'),
    )

    record_type = models.CharField(max_length=50, choices=PROCEDURE_CHOICES)
    item = models.ForeignKey(InventoryItem, on_delete=models.CASCADE, related_name='templates')
    default_quantity = models.PositiveIntegerField(default=1)
    notes = models.CharField(max_length=255, blank=True, default='')

    class Meta:
        unique_together = ('record_type', 'item')
        ordering = ['record_type', 'item__name']
        verbose_name = 'Treatment Supply Template'
        verbose_name_plural = 'Treatment Supply Templates'

    def __str__(self):
        return f"[{self.get_record_type_display()}] {self.item.name} x {self.default_quantity} {self.item.unit}"


class SupplyConsumption(models.Model):
    """
    Traceable log of actual supplies consumed during a specific patient dental treatment.
    """
    dental_record = models.ForeignKey(
        'dental_records.DentalRecord',
        on_delete=models.CASCADE,
        related_name='supply_consumptions'
    )
    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name='consumptions'
    )
    quantity = models.PositiveIntegerField()
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='recorded_consumptions'
    )
    idempotency_key = models.CharField(max_length=64, blank=True, null=True, db_index=True)
    is_reversed = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        status = " (REVERSED)" if self.is_reversed else ""
        return f"{self.item.name} x {self.quantity} for Record #{self.dental_record_id}{status}"


class StockTransaction(models.Model):
    """
    Immutable ledger of all stock quantity movements (clinical usage, restocks, adjustments, reversals).
    """
    TYPE_USAGE = 'CLINICAL_USAGE'
    TYPE_RESTOCK = 'RESTOCK'
    TYPE_ADJUSTMENT = 'ADJUSTMENT'
    TYPE_REVERSAL = 'REVERSAL'

    TRANSACTION_TYPES = (
        (TYPE_USAGE, 'Clinical Treatment Usage'),
        (TYPE_RESTOCK, 'Inventory Restock / Delivery'),
        (TYPE_ADJUSTMENT, 'Audit Manual Adjustment'),
        (TYPE_REVERSAL, 'Treatment Correction / Reversal'),
    )

    item = models.ForeignKey(
        InventoryItem,
        on_delete=models.PROTECT,
        related_name='stock_transactions'
    )
    quantity_delta = models.IntegerField(help_text="Change in quantity (+ for increase, - for decrease)")
    resulting_stock = models.IntegerField(help_text="Stock quantity balance after this movement")
    transaction_type = models.CharField(max_length=30, choices=TRANSACTION_TYPES, default=TYPE_USAGE)
    dental_record = models.ForeignKey(
        'dental_records.DentalRecord',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='inventory_transactions'
    )
    performed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='performed_stock_transactions'
    )
    notes = models.TextField(blank=True, default='')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        sign = "+" if self.quantity_delta > 0 else ""
        return f"[{self.get_transaction_type_display()}] {self.item.name}: {sign}{self.quantity_delta} (Bal: {self.resulting_stock})"
