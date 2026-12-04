# Demonstration guide

Set up with `setup.bat --demo` and sign in. About COSTRA identifies the dataset as fictional. The recorded seed reference determines the twelve included calendar months. Rerunning the seed in the same workspace leaves its records in place.

The project includes fifteen photorealistic, AI-generated garment images in `demo_assets/`. These depict the fictional demo products. Demo setup installs them as local catalog media for offline use.

1. On **Dashboard**, select **This month** and then **This year**. Point out that stock and the target's month retain their own date labels.
2. Open **Products**, find Oversized Hoodie and inspect its variants, cost history and recipe. Use **Inventory → Purchases** and search for **DEMO-PO** to trace a posted receipt.
3. Open **Production & Costing → Production batches**. Inspect a recent **DEMO-B** batch and its actual components, sellable units and postings.
4. In **Sales & Orders**, search for an order ending in **-01**. It uses two batches of the same variant. Open each linked batch and then open the original invoice.
5. Locate a returned order. Show its credit note and independent cash history. Use **Profit Analysis** for the demo month, then open the corresponding **Profit & Loss** print preview and download its PDF or XLSX.
6. In **Break-even**, enter 25,000 IQD price, 15,000 IQD variable cost and 500,000 IQD fixed expenses. The whole-unit threshold is 50 and the revenue at that volume is 1,250,000 IQD.

If a prior demonstration entered or changed records, close the managed server before using `reset_demo.bat`. The confirmation step and pre-reset backup protect the existing workspace.
