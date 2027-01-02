# Row-setback against tie-column masters

Written by `python3 -m sim.characterize.add8_setback characterize`; do not edit.

- Tie-column: `flow/add8-route/inputs/sg13g2_stdcells_add8_tie_tt_1p20v_25c.lib`
- Row-setback: `sim/characterize/add8_setback/five_cells.lib`, record `20270102-052513-ab3b347`
- Every table value is at input slew 0.1 ns and output load 0.01 pF. TT, 1.20 V, 25 C. Leakage and input capacitance have no slew or load axis.
- Delta is row-setback minus tie-column. These are comparisons, without a pass threshold.

## sg13g2_inv_1

| Metric | Unit | Arc, pin or state | Edge | Tie-column | Row-setback | Delta | Delta (%) |
|---|---|---|---|---:|---:|---:|---:|
| input capacitance | pF | `A` | average | 0.00200171 | 0.00198581 | -1.59e-05 | -0.79 |
| input capacitance | pF | `A` | rise | 0.00201539 | 0.00199958 | -1.581e-05 | -0.78 |
| input capacitance | pF | `A` | fall | 0.00198803 | 0.00197203 | -1.6e-05 | -0.80 |
| delay | ns | `A -> Y` | rise | 0.0924066 | 0.0921646 | -0.000242 | -0.26 |
| transition | ns | `A -> Y` | rise | 0.068637 | 0.0683513 | -0.0002857 | -0.42 |
| delay | ns | `A -> Y` | fall | 0.0885823 | 0.0883712 | -0.0002111 | -0.24 |
| transition | ns | `A -> Y` | fall | 0.0571144 | 0.056884 | -0.0002304 | -0.40 |
| internal energy | pJ | `A -> Y` | rise | 0.00143816 | 0.00139258 | -4.558e-05 | -3.17 |
| internal energy | pJ | `A -> Y` | fall | 0.0013257 | 0.0012799 | -4.58e-05 | -3.45 |
| leakage | pW | `!A` | static | 26.3484 | 26.3492 | +0.0008 | +0.00 |
| leakage | pW | `A` | static | 56.495 | 56.4946 | -0.0004 | -0.00 |
| leakage | pW | `average` | static | 41.4217 | 41.4219 | +0.0002 | +0.00 |

## sg13g2_nand2_1

| Metric | Unit | Arc, pin or state | Edge | Tie-column | Row-setback | Delta | Delta (%) |
|---|---|---|---|---:|---:|---:|---:|
| input capacitance | pF | `A` | average | 0.00272064 | 0.00272049 | -1.5e-07 | -0.01 |
| input capacitance | pF | `A` | rise | 0.0026155 | 0.00261462 | -8.8e-07 | -0.03 |
| input capacitance | pF | `A` | fall | 0.00282578 | 0.00282636 | +5.8e-07 | +0.02 |
| input capacitance | pF | `B` | average | 0.00284286 | 0.0028446 | +1.74e-06 | +0.06 |
| input capacitance | pF | `B` | rise | 0.00291715 | 0.00292493 | +7.78e-06 | +0.27 |
| input capacitance | pF | `B` | fall | 0.00276857 | 0.00276426 | -4.31e-06 | -0.16 |
| delay | ns | `A -> Y` | rise | 0.0975517 | 0.0971987 | -0.000353 | -0.36 |
| transition | ns | `A -> Y` | rise | 0.0721036 | 0.0716748 | -0.0004288 | -0.59 |
| delay | ns | `A -> Y` | fall | 0.0817068 | 0.0814412 | -0.0002656 | -0.33 |
| transition | ns | `A -> Y` | fall | 0.0557779 | 0.0554887 | -0.0002892 | -0.52 |
| delay | ns | `B -> Y` | rise | 0.105624 | 0.104985 | -0.000639 | -0.60 |
| transition | ns | `B -> Y` | rise | 0.0784931 | 0.0778152 | -0.0006779 | -0.86 |
| delay | ns | `B -> Y` | fall | 0.0850298 | 0.0844294 | -0.0006004 | -0.71 |
| transition | ns | `B -> Y` | fall | 0.0522566 | 0.0520069 | -0.0002497 | -0.48 |
| internal energy | pJ | `A -> Y` | rise | 0.00192749 | 0.00186091 | -6.658e-05 | -3.45 |
| internal energy | pJ | `A -> Y` | fall | 0.00239579 | 0.00232974 | -6.605e-05 | -2.76 |
| internal energy | pJ | `B -> Y` | rise | 0.00329594 | 0.00318355 | -0.0001124 | -3.41 |
| internal energy | pJ | `B -> Y` | fall | 0.00362274 | 0.00349864 | -0.0001241 | -3.43 |
| leakage | pW | `!A&!B` | static | 35.9659 | 35.9656 | -0.0003 | -0.00 |
| leakage | pW | `!A&B` | static | 78.4616 | 78.4579 | -0.0037 | -0.00 |
| leakage | pW | `A&!B` | static | 39.7706 | 39.7711 | +0.0005 | +0.00 |
| leakage | pW | `A&B` | static | 154.837 | 154.855 | +0.018 | +0.01 |
| leakage | pW | `average` | static | 77.2588 | 77.2625 | +0.0037 | +0.00 |

## sg13g2_nor2_1

| Metric | Unit | Arc, pin or state | Edge | Tie-column | Row-setback | Delta | Delta (%) |
|---|---|---|---|---:|---:|---:|---:|
| input capacitance | pF | `A` | average | 0.00294207 | 0.00294237 | +3e-07 | +0.01 |
| input capacitance | pF | `A` | rise | 0.00315381 | 0.00315422 | +4.1e-07 | +0.01 |
| input capacitance | pF | `A` | fall | 0.00273033 | 0.00273053 | +2e-07 | +0.01 |
| input capacitance | pF | `B` | average | 0.00324714 | 0.00324706 | -8e-08 | -0.00 |
| input capacitance | pF | `B` | rise | 0.00324244 | 0.00324242 | -2e-08 | -0.00 |
| input capacitance | pF | `B` | fall | 0.00325183 | 0.00325171 | -1.2e-07 | -0.00 |
| delay | ns | `A -> Y` | rise | 0.0941559 | 0.0940842 | -7.17e-05 | -0.08 |
| transition | ns | `A -> Y` | rise | 0.075767 | 0.0756839 | -8.31e-05 | -0.11 |
| delay | ns | `A -> Y` | fall | 0.0939201 | 0.0938579 | -6.22e-05 | -0.07 |
| transition | ns | `A -> Y` | fall | 0.0592071 | 0.0591382 | -6.89e-05 | -0.12 |
| delay | ns | `B -> Y` | rise | 0.0988677 | 0.0987966 | -7.11e-05 | -0.07 |
| transition | ns | `B -> Y` | rise | 0.0733259 | 0.0732343 | -9.16e-05 | -0.12 |
| delay | ns | `B -> Y` | fall | 0.102622 | 0.102559 | -6.3e-05 | -0.06 |
| transition | ns | `B -> Y` | fall | 0.0667625 | 0.0666883 | -7.42e-05 | -0.11 |
| internal energy | pJ | `A -> Y` | rise | 0.00273832 | 0.00272523 | -1.309e-05 | -0.48 |
| internal energy | pJ | `A -> Y` | fall | 0.00170254 | 0.00168919 | -1.335e-05 | -0.78 |
| internal energy | pJ | `B -> Y` | rise | 0.00420901 | 0.0041961 | -1.291e-05 | -0.31 |
| internal energy | pJ | `B -> Y` | fall | 0.00353406 | 0.00352105 | -1.301e-05 | -0.37 |
| leakage | pW | `!A&!B` | static | 81.8414 | 81.8428 | +0.0014 | +0.00 |
| leakage | pW | `!A&B` | static | 84.8812 | 84.882 | +0.0008 | +0.00 |
| leakage | pW | `A&!B` | static | 127.817 | 127.826 | +0.009 | +0.01 |
| leakage | pW | `A&B` | static | 52.0681 | 52.0702 | +0.0021 | +0.00 |
| leakage | pW | `average` | static | 86.6519 | 86.6553 | +0.0034 | +0.00 |

## sg13g2_a21oi_1

| Metric | Unit | Arc, pin or state | Edge | Tie-column | Row-setback | Delta | Delta (%) |
|---|---|---|---|---:|---:|---:|---:|
| input capacitance | pF | `A1` | average | 0.00377543 | 0.00380072 | +2.529e-05 | +0.67 |
| input capacitance | pF | `A1` | rise | 0.0038281 | 0.00385319 | +2.509e-05 | +0.66 |
| input capacitance | pF | `A1` | fall | 0.00372276 | 0.00374824 | +2.548e-05 | +0.68 |
| input capacitance | pF | `A2` | average | 0.00383451 | 0.00380065 | -3.386e-05 | -0.88 |
| input capacitance | pF | `A2` | rise | 0.00405178 | 0.00401862 | -3.316e-05 | -0.82 |
| input capacitance | pF | `A2` | fall | 0.00361725 | 0.00358268 | -3.457e-05 | -0.96 |
| input capacitance | pF | `B1` | average | 0.0031499 | 0.00311251 | -3.739e-05 | -1.19 |
| input capacitance | pF | `B1` | rise | 0.00317221 | 0.00313465 | -3.756e-05 | -1.18 |
| input capacitance | pF | `B1` | fall | 0.00312758 | 0.00309037 | -3.721e-05 | -1.19 |
| delay | ns | `A1 -> Y` | rise | 0.103367 | 0.102806 | -0.000561 | -0.54 |
| transition | ns | `A1 -> Y` | rise | 0.0855157 | 0.0848175 | -0.0006982 | -0.82 |
| delay | ns | `A1 -> Y` | fall | 0.0936913 | 0.0932495 | -0.0004418 | -0.47 |
| transition | ns | `A1 -> Y` | fall | 0.0642395 | 0.0637407 | -0.0004988 | -0.78 |
| delay | ns | `A2 -> Y` | rise | 0.112181 | 0.11154 | -0.000641 | -0.57 |
| transition | ns | `A2 -> Y` | rise | 0.092655 | 0.0918649 | -0.0007901 | -0.85 |
| delay | ns | `A2 -> Y` | fall | 0.0985059 | 0.0979636 | -0.0005423 | -0.55 |
| transition | ns | `A2 -> Y` | fall | 0.0621803 | 0.0616514 | -0.0005289 | -0.85 |
| delay | ns | `B1 -> Y` | rise | 0.100123 | 0.0996378 | -0.0004852 | -0.48 |
| transition | ns | `B1 -> Y` | rise | 0.0686682 | 0.0681185 | -0.0005497 | -0.80 |
| delay | ns | `B1 -> Y` | fall | 0.118246 | 0.117702 | -0.000544 | -0.46 |
| transition | ns | `B1 -> Y` | fall | 0.0814479 | 0.0807835 | -0.0006644 | -0.82 |
| internal energy | pJ | `A1 -> Y` | rise | 0.00389664 | 0.00379312 | -0.0001035 | -2.66 |
| internal energy | pJ | `A1 -> Y` | fall | 0.00383752 | 0.00373307 | -0.0001045 | -2.72 |
| internal energy | pJ | `A2 -> Y` | rise | 0.00531988 | 0.00520512 | -0.0001148 | -2.16 |
| internal energy | pJ | `A2 -> Y` | fall | 0.0051262 | 0.00500612 | -0.0001201 | -2.34 |
| internal energy | pJ | `B1 -> Y` | rise | 0.0065521 | 0.00643972 | -0.0001124 | -1.72 |
| internal energy | pJ | `B1 -> Y` | fall | 0.00682557 | 0.00671247 | -0.0001131 | -1.66 |
| leakage | pW | `!A1&!A2&!B1` | static | 105.591 | 105.293 | -0.298 | -0.28 |
| leakage | pW | `!A1&!A2&B1` | static | 86.4667 | 86.167 | -0.2997 | -0.35 |
| leakage | pW | `!A1&A2&!B1` | static | 122.35 | 121.996 | -0.354 | -0.29 |
| leakage | pW | `!A1&A2&B1` | static | 116.719 | 116.816 | +0.097 | +0.08 |
| leakage | pW | `A1&!A2&!B1` | static | 90.896 | 90.6535 | -0.2425 | -0.27 |
| leakage | pW | `A1&!A2&B1` | static | 116.003 | 117.156 | +1.153 | +0.99 |
| leakage | pW | `A1&A2&!B1` | static | 254.855 | 256.187 | +1.332 | +0.52 |
| leakage | pW | `A1&A2&B1` | static | 99.6966 | 101.286 | +1.589 | +1.59 |
| leakage | pW | `average` | static | 124.072 | 124.444 | +0.372 | +0.30 |

## sg13g2_o21ai_1

| Metric | Unit | Arc, pin or state | Edge | Tie-column | Row-setback | Delta | Delta (%) |
|---|---|---|---|---:|---:|---:|---:|
| input capacitance | pF | `A` | average | 0.00379228 | 0.00381201 | +1.973e-05 | +0.52 |
| input capacitance | pF | `A` | rise | 0.00388361 | 0.00390036 | +1.675e-05 | +0.43 |
| input capacitance | pF | `A` | fall | 0.00370096 | 0.00372367 | +2.271e-05 | +0.61 |
| input capacitance | pF | `B` | average | 0.00386172 | 0.00387684 | +1.512e-05 | +0.39 |
| input capacitance | pF | `B` | rise | 0.00374074 | 0.00375704 | +1.63e-05 | +0.44 |
| input capacitance | pF | `B` | fall | 0.00398271 | 0.00399664 | +1.393e-05 | +0.35 |
| input capacitance | pF | `C` | average | 0.00281388 | 0.00282409 | +1.021e-05 | +0.36 |
| input capacitance | pF | `C` | rise | 0.00285042 | 0.00284114 | -9.28e-06 | -0.33 |
| input capacitance | pF | `C` | fall | 0.00277735 | 0.00280704 | +2.969e-05 | +1.07 |
| delay | ns | `A -> Y` | rise | 0.103245 | 0.104639 | +0.001394 | +1.35 |
| transition | ns | `A -> Y` | rise | 0.0837163 | 0.0854735 | +0.001757 | +2.10 |
| delay | ns | `A -> Y` | fall | 0.091274 | 0.0935227 | +0.002249 | +2.46 |
| transition | ns | `A -> Y` | fall | 0.0619767 | 0.0648262 | +0.002849 | +4.60 |
| delay | ns | `B -> Y` | rise | 0.10805 | 0.109748 | +0.001698 | +1.57 |
| transition | ns | `B -> Y` | rise | 0.0821843 | 0.0840302 | +0.001846 | +2.25 |
| delay | ns | `B -> Y` | fall | 0.0990153 | 0.10177 | +0.002755 | +2.78 |
| transition | ns | `B -> Y` | fall | 0.0686993 | 0.0720926 | +0.003393 | +4.94 |
| delay | ns | `C -> Y` | rise | 0.115752 | 0.118438 | +0.002686 | +2.32 |
| transition | ns | `C -> Y` | rise | 0.0900406 | 0.0905597 | +0.0005191 | +0.58 |
| delay | ns | `C -> Y` | fall | 0.0953031 | 0.100586 | +0.005283 | +5.54 |
| transition | ns | `C -> Y` | fall | 0.0597142 | 0.0625608 | +0.002847 | +4.77 |
| internal energy | pJ | `A -> Y` | rise | 0.00376407 | 0.00393345 | +0.0001694 | +4.50 |
| internal energy | pJ | `A -> Y` | fall | 0.00359303 | 0.0039558 | +0.0003628 | +10.10 |
| internal energy | pJ | `B -> Y` | rise | 0.00523899 | 0.00540959 | +0.0001706 | +3.26 |
| internal energy | pJ | `B -> Y` | fall | 0.00539694 | 0.00583802 | +0.0004411 | +8.17 |
| internal energy | pJ | `C -> Y` | rise | 0.00517435 | 0.00552035 | +0.000346 | +6.69 |
| internal energy | pJ | `C -> Y` | fall | 0.00547917 | 0.0059675 | +0.0004883 | +8.91 |
| leakage | pW | `!A&!B&!C` | static | 81.5209 | 79.0652 | -2.456 | -3.01 |
| leakage | pW | `!A&!B&C` | static | 140.63 | 133.988 | -6.642 | -4.72 |
| leakage | pW | `!A&B&!C` | static | 70.7951 | 64.4537 | -6.341 | -8.96 |
| leakage | pW | `!A&B&C` | static | 176.615 | 173.473 | -3.142 | -1.78 |
| leakage | pW | `A&!B&!C` | static | 70.7785 | 64.4723 | -6.306 | -8.91 |
| leakage | pW | `A&!B&C` | static | 219.544 | 216.401 | -3.143 | -1.43 |
| leakage | pW | `A&B&!C` | static | 40.041 | 33.5795 | -6.461 | -16.14 |
| leakage | pW | `A&B&C` | static | 158.186 | 154.992 | -3.194 | -2.02 |
| leakage | pW | `average` | static | 119.764 | 115.053 | -4.711 | -3.93 |
