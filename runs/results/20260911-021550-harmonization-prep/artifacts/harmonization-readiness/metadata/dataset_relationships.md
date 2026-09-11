# Dataset relationships

| dataset | rows | gld-shaped | verdict | why |
|---|---:|---:|---|---|
| PHL_LFS_2022.dta | 1,655,205 | 32 of 55 | CONSIDER | 32 GLD-shaped variable(s); first: pufreg, 17 integer codes, every code on 5+ rows: the shape of a stratum or cluster |

## Merge sets

* set PHL_LFS_2022.dta: PHL_LFS_2022.dta

## Appends


## Issues

* PHL_LFS_2022.dta: distinct values of pufhhnum collide once padding is ignored (1, 10, 100, 1000, 10000); the padding may carry meaning (hierarchical ids), so no automatic alignment is proposed. A person decides.
