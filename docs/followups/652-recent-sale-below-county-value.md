# 652. Greens that sold lately for less than the county value

Found 2026-12-31 UTC (633, Cheap-L). The price shown is the highest of the county value and a sale in the last two years, so a lot that sold for less keeps the dearer figure. Example: 9101 NE Tillamook St, sold 2026-09 for $200,000.

- **Size (run 175, database count):** 1,034 greens have a sale within two years; 607 of those sold below the figure shown. **147 show over $100,000 a home but sold at $50,000 to $400,000 for the lot; 96 of them at over 60% of the figure shown,** so less likely to be a part sale or a family sale.
- **Decision for Steph:** count such a lot as under $100,000 a home? Pick: keep the price shown and add a filter "sold in the last two years at $100,000 a home or less", with the date and amount. The owner paid that lately and may want more.
- **If yes:** the amounts are in flats.lot_prices (recent_sale, recent_sale_month, recent_sale_lots); no scan, no colour. Read the 96 first. Freeze on new screen features is about 2027-01-11.
