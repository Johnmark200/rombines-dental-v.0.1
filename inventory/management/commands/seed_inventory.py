from decimal import Decimal
from django.core.management.base import BaseCommand
from inventory.models import ItemCategory, InventoryItem, TreatmentSupplyTemplate


class Command(BaseCommand):
    help = "Seed realistic dental clinic inventory supplies and predefined treatment supply templates (Option B)"

    def handle(self, *args, **options):
        self.stdout.write("Seeding dental categories and inventory supplies...")

        categories_data = [
            ("Infection Control & PPE", "gloves, masks, patient bibs, and sterilization barriers"),
            ("Anesthetics & Injections", "local anesthetics, cartridges, topical gels, and needles"),
            ("Oral Prophylaxis & Hygiene", "prophy paste, angles, scaling tips, and fluoride"),
            ("Restorations & Composites", "composite resins, etch, bonding primers, and matrices"),
            ("General Dental Consumables", "saliva ejectors, cotton rolls, micro-applicators, and gauze"),
            ("Endodontics & Surgery", "temporary filling materials, sutures, and surgical sponges"),
        ]

        categories = {}
        for cat_name, desc in categories_data:
            cat, created = ItemCategory.objects.get_or_create(
                name=cat_name,
                defaults={'description': desc}
            )
            categories[cat_name] = cat

        items_data = [
            # PPE & Infection Control
            ("PPE-GLV-M", "Nitrile Examination Gloves (Medium)", "Infection Control & PPE", "pair", 400, 50, Decimal("12.50")),
            ("PPE-BIB-DISP", "Disposable Patient Dental Bibs", "Infection Control & PPE", "piece", 500, 80, Decimal("3.00")),
            # Anesthetics
            ("ANES-LIDO-100", "Lidocaine 2% with Epinephrine 1:100,000 (1.8mL)", "Anesthetics & Injections", "cartridge", 120, 25, Decimal("45.00")),
            ("ANES-MEPI-300", "Mepivacaine 3% Plain (1.8mL)", "Anesthetics & Injections", "cartridge", 60, 15, Decimal("48.00")),
            ("ANES-NDL-27G", "Disposable Dental Needles 27G Long", "Anesthetics & Injections", "piece", 200, 40, Decimal("8.50")),
            ("ANES-GEL-TOP", "Topical Benzocaine Gel 20% Cherry", "Anesthetics & Injections", "jar", 15, 3, Decimal("180.00")),
            # Prophylaxis
            ("PROP-PST-MNT", "Prophy Paste Mint Medium Grit (340g)", "Oral Prophylaxis & Hygiene", "cup", 100, 20, Decimal("15.00")),
            ("PROP-ANG-DSP", "Disposable Prophy Angles", "Oral Prophylaxis & Hygiene", "piece", 150, 30, Decimal("22.00")),
            # Consumables
            ("CONS-EJC-SLV", "Disposable Saliva Ejector Tips", "General Dental Consumables", "piece", 350, 50, Decimal("4.50")),
            ("CONS-COT-RL2", "Dental Cotton Rolls #2 (Pack of 50)", "General Dental Consumables", "pack", 80, 15, Decimal("35.00")),
            ("CONS-APP-MIC", "Micro-Applicator Brushes (Fine)", "General Dental Consumables", "piece", 250, 40, Decimal("5.00")),
            ("CONS-GAU-2X2", "Surgical Gauze Sponges 2x2 (Pack of 10)", "General Dental Consumables", "pack", 120, 25, Decimal("28.00")),
            # Restorations
            ("REST-RES-A2", "Universal Light-Curing Composite Resin (Shade A2)", "Restorations & Composites", "syringe", 35, 8, Decimal("650.00")),
            ("REST-RES-A3", "Universal Light-Curing Composite Resin (Shade A3)", "Restorations & Composites", "syringe", 25, 6, Decimal("650.00")),
            ("REST-ETC-37P", "Phosphoric Acid 37% Etching Gel (3mL)", "Restorations & Composites", "syringe", 28, 6, Decimal("140.00")),
            ("REST-BND-PRM", "Total-Etch Dental Adhesive Primer (5mL)", "Restorations & Composites", "bottle", 18, 4, Decimal("850.00")),
            # Surgery & Endo
            ("ENDO-CAV-TMP", "Temporary Restorative Material (Cavit 28g)", "Endodontics & Surgery", "jar", 20, 5, Decimal("320.00")),
        ]

        items = {}
        for sku, name, cat_name, unit, stock, reorder, cost in items_data:
            item, created = InventoryItem.objects.update_or_create(
                sku=sku,
                defaults={
                    'name': name,
                    'category': categories[cat_name],
                    'unit': unit,
                    'current_stock': stock,
                    'reorder_threshold': reorder,
                    'unit_cost': cost,
                    'is_active': True,
                }
            )
            items[sku] = item

        self.stdout.write(f"Seeded {len(items)} inventory items.")

        # Predefined supply recipes (Option B workflow)
        template_definitions = [
            ('consultation', [
                ('PPE-GLV-M', 1, "Gloves for examining dentist"),
                ('PPE-BIB-DISP', 1, "Protective patient bib"),
                ('CONS-EJC-SLV', 1, "Saliva ejector for mouth inspection"),
            ]),
            ('cleaning', [
                ('PPE-GLV-M', 1, "Gloves for prophylaxis"),
                ('PPE-BIB-DISP', 1, "Patient bib"),
                ('CONS-EJC-SLV', 1, "Continuous suction"),
                ('PROP-PST-MNT', 1, "Polishing paste"),
                ('PROP-ANG-DSP', 1, "Single-use prophy angle"),
                ('CONS-COT-RL2', 1, "Isolation pack"),
            ]),
            ('restoration', [
                ('PPE-GLV-M', 1, "Restorative procedure gloves"),
                ('PPE-BIB-DISP', 1, "Patient bib"),
                ('CONS-EJC-SLV', 1, "High volume suction"),
                ('ANES-LIDO-100', 1, "Local infiltration/block"),
                ('ANES-NDL-27G', 1, "Sterile injection needle"),
                ('REST-ETC-37P', 1, "Enamel/dentin acid conditioning"),
                ('REST-BND-PRM', 1, "Adhesive bonding agent"),
                ('REST-RES-A2', 1, "Composite resin shade A2"),
                ('CONS-APP-MIC', 2, "Bond application tips"),
                ('CONS-COT-RL2', 2, "Cavity isolation rolls"),
            ]),
            ('procedure', [
                ('PPE-GLV-M', 2, "Surgical gloves (double barrier)"),
                ('PPE-BIB-DISP', 1, "Surgical patient drape"),
                ('CONS-EJC-SLV', 1, "Surgical aspirator tip"),
                ('ANES-LIDO-100', 2, "Nerve block local anesthesia"),
                ('ANES-NDL-27G', 2, "Disposable needles"),
                ('ANES-GEL-TOP', 1, "Pre-injection topical numbing"),
                ('CONS-GAU-2X2', 3, "Hemostasis gauze packs"),
            ]),
            ('emergency', [
                ('PPE-GLV-M', 1, "Emergency triage gloves"),
                ('PPE-BIB-DISP', 1, "Patient bib"),
                ('CONS-EJC-SLV', 1, "Aspirator tip"),
                ('ANES-LIDO-100', 1, "Acute pain relief anesthesia"),
                ('ANES-NDL-27G', 1, "Disposable injection needle"),
                ('ENDO-CAV-TMP', 1, "Emergency temporary cavity seal"),
                ('CONS-GAU-2X2', 2, "Bleeding control gauze"),
            ]),
        ]

        created_templates = 0
        for rec_type, supplies in template_definitions:
            for sku, def_qty, notes in supplies:
                item_obj = items.get(sku)
                if item_obj:
                    TreatmentSupplyTemplate.objects.update_or_create(
                        record_type=rec_type,
                        item=item_obj,
                        defaults={
                            'default_quantity': def_qty,
                            'notes': notes
                        }
                    )
                    created_templates += 1

        self.stdout.write(self.style.SUCCESS(f"Successfully seeded {created_templates} treatment supply templates (Option B)."))
