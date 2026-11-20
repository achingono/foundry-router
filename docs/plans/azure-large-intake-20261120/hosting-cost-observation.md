# Hosting cost observation

On November20, the public Azure Retail Prices API returned these eastus Container Apps Standard Consumption USD rates: active CPU0.000024 per vCPU-second, idle CPU0.000003 per vCPU-second, active/idle memory0.000003 per GiB-second, and requests0.40 per million. These are public list prices, not observed Azure bills or remaining credit.

The planned4-vCPU/8-GiB candidate costs approximatelyUSD93.31 per30days if one replica remains continuously idle, before any free grants, inference, requests or other services. Continuously active compute would be approximatelyUSD311.04 per30days. Max replicas does not imply continuous usage; neither figure predicts the actual bill.

The user specified fullUSD70 Azure credit and the existing router headroom policy. Its model allocation remains70 with max10/5% reserve as requested. The larger always-on hosting candidate could exceed that credit independently of model usage. A hosting preference has been requested: scale to zero when idle, retain an always-on worker despite the cost, or lower the supported request envelope for a smaller measured worker. No hosting change or request-limit reduction has been applied from this observation.

The current af-opencode recovery keeps the original small resource shape. Full-runtime native tests remain useful for the8-GiB candidate while the eventual hosting policy is resolved. Scale-to-zero, if selected, requires explicit cold-start and persistent-Table acceptance in the final scale plan; a smaller request envelope requires a reviewed capacity amendment.

Source: [Azure Retail Prices API](https://prices.azure.com/api/retail/prices), filtered to `serviceName=Azure Container Apps`, `armRegionName=eastus`, `currencyCode=USD`. Public receipt: `/private/tmp/foundry-container-apps-eastus-prices.json`.
