from django.contrib import admin
from .models import ItemCategory, InventoryItem, TreatmentSupplyTemplate, SupplyConsumption, StockTransaction


@admin.register(ItemCategory)
class ItemCategoryAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'created_at')
    prepopulated_fields = {'slug': ('name',)}


@admin.register(InventoryItem)
class InventoryItemAdmin(admin.ModelAdmin):
    list_display = ('sku', 'name', 'category', 'current_stock', 'unit', 'reorder_threshold', 'stock_status', 'is_active')
    list_filter = ('category', 'is_active')
    search_fields = ('name', 'sku')


@admin.register(TreatmentSupplyTemplate)
class TreatmentSupplyTemplateAdmin(admin.ModelAdmin):
    list_display = ('record_type', 'item', 'default_quantity', 'notes')
    list_filter = ('record_type',)


@admin.register(SupplyConsumption)
class SupplyConsumptionAdmin(admin.ModelAdmin):
    list_display = ('id', 'dental_record', 'item', 'quantity', 'recorded_by', 'is_reversed', 'created_at')
    list_filter = ('is_reversed', 'created_at')
    search_fields = ('item__name', 'dental_record__title')


@admin.register(StockTransaction)
class StockTransactionAdmin(admin.ModelAdmin):
    list_display = ('id', 'transaction_type', 'item', 'quantity_delta', 'resulting_stock', 'performed_by', 'created_at')
    list_filter = ('transaction_type', 'created_at')
    search_fields = ('item__name', 'notes')
