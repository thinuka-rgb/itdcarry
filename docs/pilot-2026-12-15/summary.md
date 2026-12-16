# ITDCarry benchmark summary

10 positive and 5 negative samples completed. Matching is by ITD length only; extra calls are not classified as false positives. Not a clinical validation.

## Positives: reference lengths recovered

| min unique reads | lengths recovered | samples fully recovered | samples with a call |
|---|---|---|---|
| 2 | 8/10 (80%) | 7/9 | 8/9 |
| 5 | 7/10 (70%) | 7/9 | 7/9 |

Not scored (non-positive published length): SRR15006418.

Recovered only by trailing calls (getITD saw part of the insert and estimated the full length; the stored sequence is partial):

| sample | length (bp) | min unique reads | insert bases seen |
|---|---|---|---|
| SRR15006545 | 63 | 2 | 7 |
| SRR15006545 | 63 | 5 | 7 |
| SRR15006524 | 78 | 2 | 45 |
| SRR15006524 | 78 | 5 | 45 |
| SRR15006544 | 90 | 2 | 18 |

## Negatives: getITD calls in samples with no fragment-analysis call

| min unique reads | samples with any call | total calls |
|---|---|---|
| 2 | 0/5 | 0 |
| 5 | 0/5 | 0 |

## Excluded reference-boundary calls

Trailing calls starting at reference base 1 are excluded before scoring (see call_exclusion_rule in each report).

| min unique reads | samples with an excluded call | excluded lengths (bp) |
|---|---|---|
| 2 | 15/15 | 33;42 |
| 5 | 12/15 | 42 |

## Per sample (min 2 unique reads)

| sample | reference | recovered | not recovered | additional getITD lengths | pairs kept |
|---|---|---|---|---|---|
| SRR15006411 | none | - | - | - | 9,298/3,808,682 |
| SRR15006473 | none | - | - | - | 8,817/4,589,231 |
| SRR15006496 | none | - | - | - | 13,583/5,538,343 |
| SRR15006511 | none | - | - | - | 7,777/4,432,231 |
| SRR15006514 | none | - | - | - | 7,544/4,550,596 |
| SRR15006395 | 21 | 21 | - | 6 | 13,997/5,227,944 |
| SRR15006418 | -3 | - | -3 | - | 4,808/15,510,791 |
| SRR15006444 | 27 | 27 | - | - | 7,703/5,785,836 |
| SRR15006453 | 192 | - | 192 | - | 10,229/6,443,051 |
| SRR15006461 | 48 | 48 | - | - | 5,253/3,480,246 |
| SRR15006506 | 21 | 21 | - | - | 9,214/7,606,158 |
| SRR15006524 | 78 | 78 | - | - | 11,361/10,882,623 |
| SRR15006544 | 90;210 | 90 | 210 | - | 10,988/6,607,184 |
| SRR15006545 | 63 | 63 | - | - | 12,699/6,323,222 |
| SRR15195862 | 21 | 21 | - | - | 3,816/15,984,165 |

