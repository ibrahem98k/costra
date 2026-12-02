# Database relationships and data flow

The administrator operates a single local workspace. Authentication uses Django's user, session and credential tables. BusinessProfile holds the one business identity and settings. WorkspacePreference holds onboarding state. Activity and Notice track operational events. ProfitTarget has one record per calendar month.

```mermaid
erDiagram
  CATEGORY ||--o{ PRODUCT : categorizes
  PRODUCT ||--o{ VARIANT : has
  VARIANT ||--o{ RECIPE_LINE : consumes
  MATERIAL ||--o{ RECIPE_LINE : appears_on
  SUPPLIER ||--o{ PURCHASE : supplies
  PURCHASE ||--o{ PURCHASE_LINE : contains
  MATERIAL ||--o{ PURCHASE_LINE : received
  VARIANT ||--o{ BATCH : produces
  BATCH ||--o{ BATCH_MATERIAL : snapshots
  MATERIAL ||--o{ BATCH_MATERIAL : issued
  MATERIAL ||--o{ RAW_MOVEMENT : records
  BATCH ||--o{ FINISHED_MOVEMENT : records
  BATCH ||--o| BATCH_LOSS : incurs
  CUSTOMER o|--o{ ORDER : places
  ORDER ||--o{ ORDER_LINE : contains
  ORDER_LINE ||--o{ ALLOCATION : allocates
  BATCH ||--o{ ALLOCATION : fulfills
  ORDER ||--o| INVOICE : snapshots
  ORDER ||--o{ PAYMENT : settles
  ORDER ||--o{ RETURN : credits
  RETURN ||--o{ RETURN_LINE : contains
  ALLOCATION ||--o{ RETURN_LINE : reverses
  RETURN ||--o| CREDIT_NOTE : snapshots
  EXPENSE_CATEGORY ||--o{ EXPENSE : classifies
  EXPENSE ||--o| EXPENSE_REVERSAL : offsets
```

```mermaid
flowchart LR
  Admin[Administrator] -->|catalog, purchases, production, sales, expenses| COSTRA
  COSTRA -->|validation, current stock, profit, documents| Admin
  subgraph COSTRA
    Intake[Authenticated Django views and forms] --> Posting[Atomic posting services]
    Posting <--> DB[(SQLite source records and ledgers)]
    DB --> Reports[Shared period queries and exports]
    Intake --> Reports
    DB --> Backups[SQLite online backup and media archives]
  end
```

Mandatory relationships are guarded by foreign keys. Order allocations reference both an order line and a batch so fulfillment can be audited. Stock chronology is enforced in posting services. SQLite constraints protect unit counts, nonnegative stored balances, exactness of the source links and active allocation uniqueness. Voids and corrections preserve source rows and append compensating movements or effective dates.

## Physical tables

The list below reflects the configured Django models. Field names use model identifiers unless a physical foreign-key column is shown.

### Core

- **core_businessprofile** — created_at, updated_at, id PK, name, address, contact, invoice_details, logo, default_variant_threshold, calculator_defaults. Constraints include core_single_business_profile.
- **core_workspacepreference** — id PK, created_at, updated_at, user_id FK → auth_user, onboarding_completed_at optional.
- **core_activity** — id PK, created_at, updated_at, actor_id FK → auth_user optional, action, entity, reference, summary.
- **core_loginthrottle** — id PK, failures, last_failure optional, blocked_until optional.
- **core_notice** — id PK, created_at, updated_at, key, message, url, read_at optional.

### Catalog

- **catalog_category** — id PK, created_at, updated_at, name, active.
- **catalog_product** — id PK, created_at, updated_at, category_id FK → catalog_category, sku, name, description, garment_type, fabric, gsm optional, print_method, print_placement, design_reference, default_price_minor, image, active.
- **catalog_variant** — id PK, created_at, updated_at, product_id FK → catalog_product, sku, color, size, override_price_minor optional, stock_threshold, active. Constraints include catalog_variant_product_color_size.

### Inventory

- **inventory_material** — id PK, created_at, updated_at, sku, name, category, garment_variant_id FK → catalog_variant optional, cost_component, base_unit, stock_microunits, value_minor, reorder_microunits, active. Constraints include inventory_material_zero_stock_zero_value, inventory_material_valid_base_unit.
- **inventory_supplier** — id PK, created_at, updated_at, name, contact, notes, active.
- **inventory_purchase** — id PK, created_at, updated_at, reference, supplier_id FK → inventory_supplier, business_date, status, notes.
- **inventory_purchaseline** — id PK, created_at, updated_at, purchase_id FK → inventory_purchase, material_id FK → inventory_material, input_quantity, input_unit, price_per_input_unit, received_microunits optional, cost_minor optional. Constraints include inventory_purchase_line_input_valid.
- **inventory_rawmovement** — id PK, created_at, updated_at, material_id FK → inventory_material, purchase_line_id FK → inventory_purchaseline optional, batch_material_id FK → production_batchmaterial optional, reversal_of_id FK → inventory_rawmovement optional, business_date, quantity_delta, value_delta_minor, stock_after, value_after_minor. Constraints include inventory_movement_has_one_source, inventory_movement_direction.
- **inventory_lowstockalert** — id PK, created_at, updated_at, material_id FK → inventory_material optional, variant_id FK → catalog_variant optional, resolved_at optional, read_at optional. Constraints include inventory_alert_has_one_stock_source, inventory_one_open_material_alert, inventory_one_open_variant_alert.

### Production

- **production_recipeline** — id PK, created_at, updated_at, variant_id FK → catalog_variant, material_id FK → inventory_material, microunits_per_item. Constraints include production_recipe_variant_material, production_recipe_quantity.
- **production_batch** — id PK, created_at, updated_at, code, variant_id FK → catalog_variant, business_date, planned_units, produced_units, defective_units, sellable_units, on_hand, reserved, stock_value_minor, total_cost_minor, printing_minor, packaging_minor, labor_minor, other_minor, recipe_snapshot, notes, status. Constraints include production_batch_plan_positive, production_batch_unit_balance, production_batch_stock_bounds, production_batch_zero_stock_zero_value, production_completed_batch_positive_output.
- **production_batchmaterial** — id PK, created_at, updated_at, batch_id FK → production_batch, material_id FK → inventory_material, planned_microunits, used_microunits, cost_minor optional, component. Constraints include production_batch_material_unique, production_material_used_positive.
- **production_finishedmovement** — id PK, created_at, updated_at, batch_id FK → production_batch, kind, business_date, allocation_id FK → sales_allocation optional, return_line_id FK → sales_returnline optional, units_delta, reserved_delta, value_delta_minor, on_hand_after, reserved_after, value_after_minor. Constraints include production_movement_reservation_bounds, production_movement_valid_source.
- **production_batchloss** — id PK, created_at, updated_at, batch_id FK → production_batch, business_date, amount_minor, reversal_date optional. Constraints include production_loss_reversal_date_valid.

### Sales

- **sales_customer** — id PK, created_at, updated_at, name, contact, address, notes, active.
- **sales_order** — id PK, created_at, updated_at, number, customer_id FK → sales_customer optional, business_date, confirmed_date optional, completed_date optional, status, notes. Constraints include sales_order_requires_confirmation_date, sales_order_completion_date_matches_status, sales_order_completion_after_confirmation.
- **sales_orderline** — id PK, created_at, updated_at, order_id FK → sales_order, variant_id FK → catalog_variant, quantity, price_minor, discount_minor, product_name, variant_label, sku, retired. Constraints include sales_line_quantity_positive, sales_line_discount_within_gross.
- **sales_allocation** — id PK, created_at, updated_at, line_id FK → sales_orderline, batch_id FK → production_batch, quantity, net_minor optional, cost_minor optional, cost_components, retired. Constraints include sales_one_allocation_per_line_batch, sales_allocation_quantity_positive.
- **sales_return** — id PK, created_at, updated_at, order_id FK → sales_order, number, business_date, reason.
- **sales_returnline** — id PK, created_at, updated_at, return_record_id FK → sales_return, allocation_id FK → sales_allocation, quantity, condition, credit_minor, cost_minor, cost_components. Constraints include sales_return_quantity_positive, sales_return_valid_condition.
- **sales_payment** — id PK, created_at, updated_at, order_id FK → sales_order, business_date, direction, amount_minor, method, reference, posting_key, compensates_id FK → sales_payment optional. Constraints include sales_payment_amount_positive, sales_payment_valid_direction.
- **sales_invoice** — id PK, created_at, updated_at, order_id FK → sales_order, number, business_date, total_minor, snapshot.
- **sales_creditnote** — id PK, created_at, updated_at, return_record_id FK → sales_return, number, business_date, total_minor, snapshot.

### Finance

- **finance_expensecategory** — id PK, created_at, updated_at, name, active.
- **finance_expense** — id PK, created_at, updated_at, reference, category_id FK → finance_expensecategory, classification, amount_minor, business_date, description, notes, posted_at optional. Constraints include finance_expense_amount_positive, finance_expense_classification_valid.
- **finance_expensereversal** — id PK, created_at, updated_at, expense_id FK → finance_expense, business_date, reason.
- **finance_profittarget** — id PK, created_at, updated_at, month, amount_minor. Constraints include finance_target_first_of_month, finance_target_positive.
