# Auction check: the model's first auctions against the auctions held

Baseline, seeds [1, 2, 3, 4, 5], code at 0233119. No model parameter was set to reproduce these results.

| auction | model, median [range] | held | difference | implied cost factor |
|---|---|---|---|---|
| CfD strike, offshore wind (£/MWh, 2024 prices) | 104.6 [103.8–106.2] | AR7 91.2 (AR6 82.0) | +15 % | 0.81 |
| CfD strike, onshore wind (£/MWh, 2024 prices) | 56.2 [54.5–56.9] | AR7 72.2 (AR6 70.9) | -22 % | 1.31 |
| CfD strike, solar (£/MWh, 2024 prices) | 64.9 [64.4–65.2] | AR7 65.2 (AR6 69.7) | -0 % | 1.00 |
| Capacity Market T-4, delivery 2029 (£/kW/yr) | 11.7 [11.7–11.7] | 27.1 | -57 % | – |

Implied cost factor: the factor on capital cost at which the model's clearing strike would equal the AR7 strike
(reference firm, the technology's hurdle rate). Below 1: winning bidders priced in lower costs, a higher yield or a
lower return than the published assumptions; above 1: the opposite.
