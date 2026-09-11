# Dataset relationships

| dataset | rows | gld-shaped | verdict | why |
|---|---:|---:|---|---|
| hhrv.dta | 132,844 | 18 of 32 | CONSIDER | 18 GLD-shaped variable(s); first: state_hhrv, 34 integer codes, every code on 5+ rows: the shape of a stratum or cluster |
| hhv1.dta | 101,920 | 18 of 37 | CONSIDER | 18 GLD-shaped variable(s); first: b1q3_hhv1, two codes ['1', '2'] split 55%/45%: the shape of a GLD yes-no variable |
| perrv.dta | 504,440 | 44 of 104 | CONSIDER | 44 GLD-shaped variable(s); first: state_perrv, 34 integer codes, every code on 5+ rows: the shape of a stratum or cluster |
| perv1.dta | 418,159 | 64 of 139 | CONSIDER | 64 GLD-shaped variable(s); first: b1q3_perv1, two codes ['1', '2'] split 58%/42%: the shape of a GLD yes-no variable |

## Merge sets

* set hhrv.dta: hhrv.dta
* set hhv1.dta: hhv1.dta
* set perrv.dta: perrv.dta
* set perv1.dta: perv1.dta

## Appends


## Issues

* none
