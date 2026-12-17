# GLD harmonization process

Draft updated December 16, 2026.

National statistical offices (NSOs) often use different variable names and codes for the same information. Harmonization converts each survey’s raw data schema into the predefined schema of the Global Labor Database (GLD). The [GLD data dictionary](https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/GLD%20data%20dictionary.md) defines the common variables and their codes. GLD aligns its labor measures with international statistical standards, including those of the International Labour Organization (ILO).

### Comparing marital status across countries

Countries differ in how they recognize marriage and record marital status in surveys. In Kenya, for example, the 2021 survey used code `1` for monogamous marriages and code `2` for polygamous marriages. In Ghana’s 2015 survey, code `2` meant that a couple lived together in a consensual union. In Türkiye’s 2023 survey, it simply meant married.

To make the results comparable across countries, we map each survey code to a common category based on what it means in that survey. For example, both Kenyan marriage codes map to “Married” in GLD, while Ghana’s code `2` maps to “Living together.”

The table shows how each survey’s responses fit into three of the marital status categories in the [GLD manual’s demography chapter](https://github.com/worldbank/gld/blob/main/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Demography.md).

| Survey and source variable | Married (`marital = 1`) | Living together (`marital = 3`) | Divorced or separated (`marital = 4`) |
|---|---|---|---|
| [Kenya, 2021 KCHS](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/KEN/KEN_2021_KCHS/KEN_2021_KCHS_V02_M_V01_A_GLD/Programs/KEN_2021_KCHS_V02_M_V01_A_GLD_ALL.do) · `b07` | `1` Monogamous marriage or `2` Polygamous marriage | `3` Living together | `4` Separated or `5` Divorced |
| [Ghana, 2015 LFS](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/GHA/GHA_2015_LFS/GHA_2015_LFS_V01_M_V01_A_GLD/Programs/GHA_2015_LFS_V01_M_V01_A_GLD_ALL.do) · `s1q7` | `1` Married | `2` Consensual union | `3` Separated or `4` Divorced |
| [Türkiye, 2023 HLFS](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/TUR/TUR_2023_HLFS/TUR_2023_HLFS_V01_M_V01_A_GLD/Programs/TUR_2023_HLFS_V01_M_V01_A_GLD_ALL.do) · `MEDENI_DURUM` | `2` Married | No separate category | `3` Divorced |

Türkiye’s survey did not identify people living together as a separate group. We therefore cannot use this question to count couples in consensual unions.

### Two approaches to harmonization

When an NSO repeats a survey, we can **reuse the previous harmonization** for each GLD variable whose mapping still applies. In Mexico’s ENOE, for example, the marital status column changed from `sdem_e_con` to `e_con`, but the same categories still mapped to the same GLD codes.

We **harmonize from scratch** when there is no suitable earlier round. If only one mapping breaks, we rebuild that variable and check any other variables that depend on it.

### Why reuse previous harmonizations?

The main reason to reuse earlier work is to keep results comparable over time. When a survey measures the same concept in the same way, we should apply the same harmonization rules from one round to the next.

Suppose the employment rate rises between two survey rounds. Did more people find work? Did the survey change how it measured employment? Or did we change how we classified respondents? Comparing the source data and code across rounds helps us investigate how much each factor contributed.

Harmonizing each dataset independently makes it easy to overlook decisions carried over from earlier rounds. By starting with the previous do-file, we can trace which source variables, definitions and classifications changed, record when and why we revised a rule, and flag any break in comparability. Focusing AI review on those changes also saves processing time and tokens.

### What can change between survey rounds?

The same column name or code can mean different things across rounds. Compare the survey definitions, the data released and the rules in each do-file before deciding what to reuse. Several changes can occur together. Where the years are several rounds apart, the change may have occurred in between.

**Worth flagging?** ✓ means to document the change in each place listed. ✗ means no separate note is needed. Run the checks in “How to handle it” in either case.

| Change | Survey | Earlier round | Later round | How to handle it | Worth flagging? | Where to document it |
|---|---|---|---|---| :---: |---|
| No change | Mexico, ENOE | [2005](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/MEX/MEX_2005_ENOE/MEX_2005_ENOE_V02_M_V02_A_GLD/Programs/MEX_2005_ENOE_V02_M_V02_A_GLD_ALL.do#L629-L635) used `sdem_e_con` for marital status. | [2008](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/MEX/MEX_2008_ENOE/MEX_2008_ENOE_V02_M_V02_A_GLD/Programs/MEX_2008_ENOE_V02_M_V02_A_GLD_ALL.do#L629-L635) used the same column and mapping. | Reuse and test the block. | ✗ | — |
| Column renamed | Mexico, ENOE | [2008](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/MEX/MEX_2008_ENOE/MEX_2008_ENOE_V02_M_V02_A_GLD/Programs/MEX_2008_ENOE_V02_M_V02_A_GLD_ALL.do#L629-L635) used `sdem_e_con`. | [2013](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/MEX/MEX_2013_ENOE/MEX_2013_ENOE_V01_M_V02_A_GLD/Programs/MEX_2013_ENOE_V01_M_V02_A_GLD_ALL.do#L482-L488) used `e_con` with the same mapping. | Update the column name. | ✗ | — |
| Name and data conversion changed | Indonesia, Sakernas | [1998](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/IDN/IDN_1998_SAKERNAS/IDN_1998_Sakernas_v01_M_v07_A_GLD/Programs/IDN_1998_Sakernas_v01_M_v07_A_GLD_ALL.do#L422-L429) converted `b3p6` to a number. | [2009](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/IDN/IDN_2009_SAKERNAS/IDN_2009_Sakernas_v01_M_v01_A_GLD/Programs/IDN_2009_Sakernas_v01_M_v01_A_GLD_ALL.do#L377-L383) used `statk` directly. | Check the storage type and update the conversion. | ✗ | — |
| Category mapping changed | Türkiye, HLFS | [2008](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/TUR/TUR_2008_HLFS/TUR_2008_HLFS_V01_M_V03_A_GLD/Programs/TUR_2008_HLFS_V01_M_V03_A_GLD_ALL.do#L405-L411) mapped `s19 = 4` to married. | [2009](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/TUR/TUR_2009_HLFS/TUR_2009_HLFS_V01_M_V01_A_GLD/Programs/TUR_2009_HLFS_V01_M_V01_A_GLD_ALL.do#L342-L348) mapped `s24 = 4` to widowed. | Review every category before reusing the mapping. | ✓ | Variable card |
| Missing-value rule changed | Mexico, ENOE | [2008](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/MEX/MEX_2008_ENOE/MEX_2008_ENOE_V02_M_V02_A_GLD/Programs/MEX_2008_ENOE_V02_M_V02_A_GLD_ALL.do#L1285-L1308) set weekly hours (`whours`) to missing for both `0` and `999`. | [2013](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/MEX/MEX_2013_ENOE/MEX_2013_ENOE_V01_M_V02_A_GLD/Programs/MEX_2013_ENOE_V01_M_V02_A_GLD_ALL.do#L1012-L1046) still excluded `999`. Zero alone no longer triggered exclusion. The code also excluded `p4 = 4`. | Check what zero means and compare how many workers enter the average under each rule. | ✗ | — |
| Additional input used | Türkiye, HLFS | [2008](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/TUR/TUR_2008_HLFS/TUR_2008_HLFS_V01_M_V03_A_GLD/Programs/TUR_2008_HLFS_V01_M_V03_A_GLD_ALL.do#L684-L690) derived labor status from `durum`. | [2009](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/TUR/TUR_2009_HLFS/TUR_2009_HLFS_V01_M_V01_A_GLD/Programs/TUR_2009_HLFS_V01_M_V01_A_GLD_ALL.do#L639-L647) also checked `s29`. | Review which respondents the extra condition affects. | ✓ | Caveats table |
| Partial loss of information | Rwanda, LFS | [2017](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/RWA/RWA_2017_LFS/RWA_2017_LFS_V01_M_V01_A_GLD/Programs/RWA_2017_LFS_V01_M_V01_A_GLD_ALL.do) included in-kind payments from `D15A`. | [2018](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/RWA/RWA_2018_LFS/RWA_2018_LFS_V01_M_V01_A_GLD/Programs/RWA_2018_LFS_V01_M_V01_A_GLD_ALL.do) covered cash wages only. | Document the narrower measure before comparing wages. | ✓ | Caveats table |
| Source unavailable in one release | Rwanda, LFS | [2018](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/RWA/RWA_2018_LFS/RWA_2018_LFS_V01_M_V01_A_GLD/Programs/RWA_2018_LFS_V01_M_V01_A_GLD_ALL.do) used `cash` to populate `wage_no_compen`. | [2019](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/RWA/RWA_2019_LFS/RWA_2019_LFS_V01_M_V01_A_GLD/Programs/RWA_2019_LFS_V01_M_V01_A_GLD_ALL.do) had no earnings data. The do-file left the variable missing. | Look for an equivalent source. If none exists, record the gap and leave wages missing. | ✓ | Caveats table |
| Information restored | Rwanda, LFS | [2019](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/RWA/RWA_2019_LFS/RWA_2019_LFS_V01_M_V01_A_GLD/Programs/RWA_2019_LFS_V01_M_V01_A_GLD_ALL.do) had no earnings data. | [2020](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/RWA/RWA_2020_LFS/RWA_2020_LFS_V01_M_V01_A_GLD/Programs/RWA_2020_LFS_V01_M_V01_A_GLD_ALL.do) supplied cash pay (`D12A`), in-kind pay (`D15A`) and a pay range (`D17`) when both amounts were missing. | Rebuild the wage measure, align pay periods and check estimates based on ranges. | ✓ | Caveats table |
| Measurement discontinued | [Sri Lanka](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/Support/B%20-%20Country%20Survey%20Details/LKA/LFS/1.%20Introduction%20to%20Sri%20Lanka%20LFS.md), LFS | [2004](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/LKA/LKA_2004_LFS/LKA_2004_LFS_V01_M_V02_A_GLD/Programs/LKA_2004_LFS_V01_M_V02_A_GLD_ALL.do) measured both weekly and annual activity. | By [2006](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/LKA/LKA_2006_LFS/LKA_2006_LFS_V01_M_V02_A_GLD/Programs/LKA_2006_LFS_V01_M_V02_A_GLD_ALL.do), only the weekly measure remained. | Leave `lstatus_year` missing. A week cannot stand in for a year. | ✓ | Caveats table |
| New question and routing | [Zimbabwe](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/Support/A%20-%20Guides%20and%20Documentation/GLD%20Manual%20Files/Survey%20&%20ID%20module.md), LFS | [2014](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/ZWE/ZWE_2014_LFS/ZWE_2014_LFS_V01_M_V01_A_GLD/Programs/ZWE_2014_LFS_V01_M_V01_A_GLD_ALL.do) used question `q27` to identify employment. | By [2019](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/ZWE/ZWE_2019_LFS/ZWE_2019_LFS_V01_M_V02_A_GLD/Programs/ZWE_2019_LFS_V01_M_V02_A_GLD_ALL.do), a new question about the purpose of farming helped determine who answered the main job question. | Review the route to `mj1`, including farmers who also work for pay. | ✓ | Country Survey Details and caveats table |
| Newly released detail | [Bosnia and Herzegovina](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/Support/B%20-%20Country%20Survey%20Details/BIH/LFS/1.%20Introduction%20to%20Bosnia%20and%20Herzegovina%20Labor%20Force%20Survey.md), LFS | [2009](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/BIH/BIH_2009_LFS/BIH_2009_LFS_V01_M_V02_A_GLD/Programs/BIH_2009_LFS_V01_M_V02_A_GLD_ALL.do) released wage bands to GLD. | [2010](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/BIH/BIH_2010_LFS/BIH_2010_LFS_V01_M_V02_A_GLD/Programs/BIH_2010_LFS_V01_M_V02_A_GLD_ALL.do) released exact amounts that the survey already collected. | Revisit the missing wage output using `iznospla`. | ✓ | Country Survey Details and caveats table |
| Question repurposed | [Mongolia](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/Support/B%20-%20Country%20Survey%20Details/MNG/LFS/Employment%20Status.md), LFS | [2023](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/MNG/MNG_2023_LFS/MNG_2023_LFS_V01_M_V01_A_GLD/Programs/MNG_2023_LFS_V01_M_V01_A_GLD_ALL.do) used `E11` to identify paid work. | [2024](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/MNG/MNG_2024_LFS/MNG_2024_LFS_V01_M_V01_A_GLD/Programs/MNG_2024_LFS_V01_M_V01_A_GLD_ALL.do) gave `E11` a different meaning and used payment type `E18` to identify paid work. | Rebuild the paid and unpaid branches for employees and apprentices. | ✓ | Caveats table |
| Definition changed | [Türkiye](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/Support/B%20-%20Country%20Survey%20Details/TUR/HLFS/Labor%20Status.md), HLFS | [2020](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/TUR/TUR_2020_HLFS/TUR_2020_HLFS_V01_M_V01_A_GLD/Programs/TUR_2020_HLFS_V01_M_V01_A_GLD_ALL.do) coded employment as `DURUM = 1`. | [2021](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/TUR/TUR_2021_HLFS/TUR_2021_HLFS_V01_M_V01_A_GLD/Programs/TUR_2021_HLFS_V01_M_V01_A_GLD_ALL.do) kept the code, but production mainly for own use no longer qualified on its own. | Document the break before comparing employment rates. | ✓ | Country Survey Details and caveats table |
| Eligibility changed | Sri Lanka, LFS | The minimum age for labor statistics was [10 in 2012](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/LKA/LKA_2012_LFS/LKA_2012_LFS_V01_M_V03_A_GLD/Programs/LKA_2012_LFS_V01_M_V03_A_GLD_ALL.do). | The minimum age rose to [15 in 2013](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/GLD/LKA/LKA_2013_LFS/LKA_2013_LFS_V01_M_V03_A_GLD/Programs/LKA_2013_LFS_V01_M_V03_A_GLD_ALL.do). | Compare people aged 15 and above across these years. | ✓ | Country Survey Details and caveats table |
| Unit changed in the code | Philippines, LFS | [2017](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/PHL/PHL_2017_LFS/PHL_2017_LFS_v01_M_v01_A_GLD/Programs/PHL_2017_LFS_v01_M_v01_A_GLD_ALL.do#L1433-L1454) used the reported pay period. | [2019](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/PHL/PHL_2019_LFS/PHL_2019_LFS_V01_M_V06_A_GLD/Programs/PHL_2019_LFS_V01_M_V06_A_GLD_ALL.do#L1194-L1211) assigned daily pay to employed respondents. | Check that `unitwage` matches the pay period. Explain the choice in the do-file. | ✓ | Do-file note and caveats table |
| Classification changed | Thailand, LFS | Q1 2010 used `occup` with [ISCO-88](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/THA/THA_2010_LFS-Q1/THA_2010_LFS-Q1_v01_M_v03_A_GLD/Programs/THA_2010_LFS-Q1_v01_M_v03_A_GLD_ALL.do#L116-L119). | Q3 2011 used `occup` with [ISCO-08](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/THA/THA_2011_LFS-Q3/THA_2011_LFS-Q3_v01_M_v02_A_GLD/Programs/THA_2011_LFS-Q3_v01_M_v02_A_GLD_ALL.do#L110-L113). | Check the classification and its exclusions before grouping occupations. | ✓ | Country Survey Details and caveats table |
| Record structure changed | India, EUS | [1999](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/IND/IND_1999_EUS/IND_1999_EUS_V01_M_V06_A_GLD/Programs/IND_1999_EUS_V01_M_V06_A_GLD_ALL.do#L115-L353) matched one weekly activity record to each member. | In [2007](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/IND/IND_2007_EUS/IND_2007_EUS_V01_M_V05_A_GLD/Programs/IND_2007_EUS_V01_M_V05_A_GLD_ALL.do#L98-L212), multiple activity records could match one member. | Check record counts and unmatched people before estimating totals. | ✗ | — |
| Reporting period changed | Mexico, ENOE | [2008](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/MEX/MEX_2008_ENOE/MEX_2008_ENOE_V02_M_V02_A_GLD/Programs/MEX_2008_ENOE_V02_M_V02_A_GLD_ALL.do#L398-L414) pooled quarters and adjusted `fac`. | [2013](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/MEX/MEX_2013_ENOE/MEX_2013_ENOE_V01_M_V02_A_GLD/Programs/MEX_2013_ENOE_V01_M_V02_A_GLD_ALL.do#L297-L300) used `fac` directly for first-quarter data. | Check the period represented by each estimate. | ✓ | Country Survey Details, [Weights and reporting periods](#weights-and-reporting-periods) |
| Interview mode and sample coverage changed | [South Africa](https://www.statssa.gov.za/publications/P0211/Presentation%20QLFS%20Q2_2020.pdf#page=2), QLFS | Q1 2020 provided the original sample. | Q2 2020 reused the sample for telephone interviews. Only households with contact numbers could participate. | Review coverage and weight adjustments before comparing totals. | ✓ | Country Survey Details and caveats table |

**Missing values.** A survey may use a number to indicate that no answer was recorded. The meaning depends on the question. In India’s [2007](https://github.com/worldbank/gld/blob/29cca2513c7e66f0fa5443aeb06c4e9efa71b0ca/GLD/IND/IND_2007_EUS/IND_2007_EUS_V01_M_V05_A_GLD/Programs/IND_2007_EUS_V01_M_V05_A_GLD_ALL.do#L1434-L1441) EUS, the labor status code `98` counted as employed, while `99` counted as missing. In Mexico, the do-files show a change in how GLD treated zero hours. They do not establish that the survey changed the meaning of zero.

The [Rwanda survey notes](https://github.com/worldbank/gld/blob/24fb04328ec6556d571766064e87cfc87cb00f51/Support/B%20-%20Country%20Survey%20Details/RWA/LFS/Deriving%20employment%20variables.md) confirm which earnings data were available each year. A missing source in one release does not establish that the NSO stopped asking the question. The return of earnings data in 2020 shows why we check the full inventory even when the previous do-file left a variable empty.

### Weights and reporting periods

A routine adjustment to a weight needs no separate flag if the estimate still represents the same period and population. When reporting switches between quarterly and annual estimates, document the change under **Weights and reporting periods** in Country Survey Details. Record which quarters each estimate covers, which weight the survey provides and how the harmonization combines or rescales weights. Check weighted population totals against published figures for the same period.

In Mexico’s ENOE example, the 2008 do-file pooled quarters while the 2013 do-file used only the first quarter. Comparing the two estimates directly could confuse seasonal differences with changes over time.

See the [cross-country evidence review](evidence/Changes%20across%20GLD%20survey%20rounds.md) for the underlying code comparisons, other examples and the limits of a screen of 592 paired blocks.

## Table of contents

- [Bird's-eye view](#birds-eye-view)
- [1. The reuse check](#1-the-reuse-check)
  - [1A. Reconcile inputs](#1a-reconcile-inputs)
- [2. Trace source variables](#2-trace-source-variables)
- [3. Compare variable profiles](#3-compare-variable-profiles)
  - [3A. Assess new and changed columns](#3a-assess-new-and-changed-columns)
  - [3B. Flag and document changes](#3b-flag-and-document-changes)
- [4. The variable workflow](#4-the-variable-workflow)
  - [Chart 1. Step 1a and 1b: make the shortlist](#chart-1-step-1a-and-1b-make-the-shortlist)
  - [Chart 2. Step 1c and 1d: choose the approach](#chart-2-step-1c-and-1d-choose-the-approach)
  - [Chart 3. Check multiple source columns](#chart-3-check-multiple-source-columns)
  - [Chart 4. Confirm that no source exists](#chart-4-confirm-that-no-source-exists)
  - [Chart 5. Compare the ways and choose one](#chart-5-compare-the-ways-and-choose-one)
  - [Chart 6. The later steps](#chart-6-the-later-steps)

## Bird's-eye view

[Mermaid source](diagrams/00-birds-eye-view.mmd)

Start with the survey files, visit and module that supplied the data. Choose a reference round, then decide separately for each GLD variable whether to reuse, adapt or rebuild its code. Questionnaire similarity guides investigation. No score authorizes reuse or rules out an entire round.

The change register feeds two independent decisions. Choose the mapping for each variable and determine where to document changes, even if the code stays the same. For a first harmonization, build all variables and prepare the usual survey and variable records.

The orchestrator tracks file versions, dependencies, decisions and outstanding exceptions. Scripts produce inventories, comparisons and tests. Analysts and AI agents examine conflicting evidence and propose mappings. A human reviewer resolves uncertainty and approves the data, code and documentation together.

```mermaid
flowchart TD
  Start(["New survey round"]) --> Prep["Match files, visits and modules<br/>Build source profiles"]
  Prep --> Prior{"Prior GLD harmonization?"}
  Prior -->|Yes| Ref["Select a reference round<br/>Trace prior inputs and compare inventories"]
  Ref --> Check["Check availability, meaning and distributions<br/>Investigate changes and new sources"]
  Check --> Register["Record findings in the change register"]
  Prior -->|No| Build
  Prior -->|No| Docs
  Register --> Route{"Which action fits each GLD variable?"}
  Register --> Docs["Prepare documentation and caveats"]
  Route --> Keep["Reuse tested code"]
  Route --> Adapt["Adapt the mapping"]
  Route --> Build["Build from scratch"]
  Keep --> Run
  Adapt --> Run
  Build --> Run["Assemble and run the survey do-file"]
  Run --> Test["Validate outputs and compare rounds where possible"]
  Test --> Issues{"Unresolved findings?"}
  Issues -->|Yes| Fix["Investigate and update the change register"]
  Fix --> Register
  Issues -->|No| Review{"Human approval of data, code and documentation?"}
  Docs --> Review
  Review -->|Revise| Fix
  Review -->|Approved| Release(["Release and archive the approved version"])

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class Start,Register,Run,Release stage
  class Prep,Ref,Check,Keep,Adapt,Build,Test,Docs,Fix action
  class Prior,Route,Issues,Review decision
  click Ref href "#1-the-reuse-check" "Select a reference"
  click Check href "#3-compare-variable-profiles" "Compare inputs"
  click Register href "#3b-flag-and-document-changes" "Document findings"
  click Docs href "#3b-flag-and-document-changes" "Documentation"
  click Route href "#1-the-reuse-check" "Reuse check"
  click Adapt href "#1a-reconcile-inputs" "Reconcile inputs"
  click Build href "#4-the-variable-workflow" "Variable workflow"
```

## 1. The reuse check

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/01-reuse-check.mmd)

**Select the reference.** Match the survey series, target population, observation unit, visit and module to the files read by each candidate do-file. Check release versions and the quality of previous validation. Trace candidate dependencies under section 2. Among methodologically comparable rounds, prefer the one with the best coverage of verified inputs and the fewest unresolved critical dependencies. A missing weight or join key can outweigh many matching names. Record the alternatives and reasons, including any variable that needs a different reference. Also compare with the immediately preceding round for documentation when available.

**Use text as context.** For comparable, readable forms, normalize case and whitespace and form sets of distinct consecutive five-word sequences. Divide the shared count by the union for exact Jaccard, by the earlier set size for retention and by the current size for coverage. High retention with lower coverage suggests additions. The reverse suggests omissions. Check the modules before interpreting either. MinHash may shortlist large collections. Mark incomplete, incomparable or empty evidence unavailable and continue with source files, codebooks and survey notes.

**Test the block.** Require at least 99.9% agreement on the same prior records before copying code. Align identifiers and compare missing values as well as valid values. Investigate every discrepancy. If replication fails or cannot run, rewrite and validate the block using the supported logic. Test every route on current records. A prior match creates no target for current rates.

For Sri Lanka LFS 2022, the 2020 form scored 98.12% Jaccard but its script referenced two absent names, wgt and strata. The 2021 form scored 89.51% and all 57 candidate names carried over. Investigate 2021 first. Its labels repeat the field names, so evidence of meaning must come from elsewhere.

```mermaid
flowchart TD
  Prior{"Earlier GLD harmonization?"} -->|No| All["Build all variables and prepare documentation"]
  Prior -->|Yes| Text["Align visits and modules<br/>Compare usable forms and survey methods"]
  Text --> Full["Trace candidate inputs and select a reference<br/>Check availability and compatibility"]
  Full --> Scan["Scan complete inventories for new sources<br/>Resolve exceptions and record evidence"]
  Scan -.-> Doc["Assess documentation independently in 3B"]
  Scan --> Route{"Combined finding for each GLD variable?"}
  Route -->|Unchanged| Copy{"Does the copied block reproduce<br/>at least 99.9% of prior results<br/>on the prior data?"}
  Route -->|Equivalent after substitution| Adapt["Reconcile inputs and test the adaptation"]
  Route -->|Missing inputs or better mapping| New
  Copy -->|No or unavailable| Rewrite["Rewrite using prior logic"]
  Copy -->|Yes| Test
  Rewrite --> Test{"Current data checks pass<br/>and reviewer approves?"}
  Test -->|Yes| Use(["Include approved block"])
  Adapt -->|Validated and approved| Use
  Adapt -->|Unresolved or rejected| New
  Test -->|No| New["Re-harmonize only this variable"]

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class All,New,Use stage
  class Text,Full,Scan,Adapt,Rewrite,Doc action
  class Prior,Route,Copy,Test decision
```

## 1A. Reconcile inputs

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/01a-reconcile-inputs.mmd)

Use the GLD definition, prior logic, profiles and codebook to establish equivalence. Record each substitution and verify expected GLD codes, skips and missing values on current data. Return unresolved or rejected blocks to the variable workflow.

```mermaid
flowchart TD
  Input(["Missing column or changed categories"]) --> Evidence["Compare the old block with<br/>both profiles and the codebook"]
  Evidence --> Match{"Can every new input preserve<br/>the previous GLD mapping?"}
  Match -->|Yes| Adapt["Update column references or recode values"]
  Match -->|No or uncertain| Restart["Restart the variable workflow"]
  Adapt --> Test{"Do the results match the expected<br/>GLD codes, skips and missing values?"}
  Test -->|No or unverified| Restart
  Test -->|Yes| Review{"Does a reviewer approve the<br/>documented change and results?"}
  Review -->|Rejected| Restart
  Review -->|Approved| Use["Include the adapted block<br/>in the survey do file"]

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class Input,Use stage
  class Evidence,Adapt,Restart action
  class Match,Test,Review decision
```

## 2. Trace source variables

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/02-check2-find-a-change.mmd)

Capture every source column used by each output, including indirect inputs. Resolve dynamic references before approving reuse. If the prior block is missing or dependencies remain unknown, re-harmonize that variable.

```mermaid
flowchart TD
  IN(["Previous survey do file"]) --> Blocks["Identify each GLD output and all<br/>statements that contribute to it"]
  Blocks --> Trace["Follow intermediate variables, macros<br/>and included files back to raw inputs"]
  Trace --> Add["Include conditions, filters, merge keys,<br/>weights and upstream GLD dependencies"]
  Add --> Complete{"All dependencies resolved?"}
  Complete -->|No| Flag["Flag affected blocks for inspection<br/>Exclude from automatic reuse"]
  Complete -->|Yes| Table["Record each GLD variable, source file,<br/>column and role in the calculation"]
  Table --> Full(["Check availability and compatibility<br/>for every verified dependency"])
  Flag --> Inspect{"Can inspection resolve the inputs?"}
  Inspect -->|Yes| Table
  Inspect -->|No| New(["Rebuild the affected variable"])

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,New,Full stage
  class Blocks,Trace,Add,Flag,Table action
  class Complete,Inspect decision
```

## 3. Compare variable profiles

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/03-check2-standard-text.mmd)

**Availability.** For each GLD output, list distinct required source fields by file, module and visit. Report names found anywhere separately from names found in the correct module. Divide each count by the number of required inputs and list exceptions. Treat static script matches as candidates until indirect references and joins are resolved. Report unavailable denominators as unknown.

**Compatibility.** For each required field, record both names, storage types, variable labels, value labels by code, observed values, missing rules and evidence sources. Compare storage, descriptive labels and category mappings separately. Normalize case and whitespace for text comparisons. Flag blank, generic, name-only or unreadable descriptions. Record absent lists separately from matching lists. Mark category checks inapplicable for genuinely uncoded measures after checking units and scale. Record counts for matches, discrepancies, missing evidence and inapplicable checks against the full input list.

| Finding | Required action |
|---|---|
| Verified match | Confirm the concept, population, routing, units, reference period and applicable categories. Test the prior logic. |
| Insufficient evidence | Resolve weak labels or undocumented codes with questionnaires, codebooks, survey notes and observed distributions. Escalate remaining uncertainty. |
| Metadata discrepancy | Check whether a type, label or category difference changes interpretation. Document a correction even if the mapping stays the same. |
| Missing input | Search for renamed or replacement sources in the correct module. Reconcile proven substitutions under 1A. |
| New input | Assess gains for existing mappings, proxies and gaps under 3A, even when all prior inputs match. |

**Reusability.** Compare category shares, missingness, ranges and eligibility on comparable populations, including apparently unchanged inputs. Investigate shifts against source documentation and collection changes. Check shared keys, joins, weights and classification versions once and propagate exceptions to all dependent outputs. Reuse requires resolved evidence for every required input and successful tests. Adapt if a verified substitution preserves the concept. Otherwise reopen the variable workflow. Hold unresolved cases for review.

For example, Sri Lanka’s p15 retained its name and generic label while the disability scale reversed in 2023. In India PLFS, the 2020 firm-size labels omitted observed codes 4 and 9. Both first-visit forms and both GLD scripts supported unchanged brackets. Record the documentation discrepancy separately from the coding decision.

```mermaid
flowchart TD
  IN(["One GLD variable and its dependencies"]) --> Pair{"Required names in the right modules?"}
  Pair -->|Missing| Find["Find and verify replacement sources"]
  Pair -->|Present| Codes["Check types, informative labels, applicable codes<br/>and observed values"]
  Find --> Codes
  Codes --> Evidence{"Missing evidence or discrepancy?"}
  Evidence -->|Yes| Resolve["Check forms, codebooks, definitions and routing"]
  Resolve --> Shift
  Evidence -->|No| Shift{"Unusual distribution or eligibility shift?"}
  Shift -->|Yes| Check["Investigate coverage and coding changes"]
  Check --> Same
  Shift -->|No| Same{"All required inputs verified<br/>without code changes?"}
  Same -->|Yes| Keep(["Propose reuse"])
  Same -->|No| Eq{"Can documented substitutions<br/>preserve the mapping?"}
  Eq -->|Yes| Adapt(["Propose adaptation"])
  Eq -->|No or unresolved| New(["Propose re-harmonization"])
  Keep --> Scan["Combine with the inventory scan in 3A"]
  Adapt --> Scan
  New --> Scan

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,Keep,Adapt,New stage
  class Find,Codes,Check,Scan,Resolve action
  class Pair,Evidence,Shift,Same,Eq decision
```

## 3A. Assess new and changed columns

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/03a-new-and-changed-columns.mmd)

For each aligned module, report inventory Jaccard for names, for name–type–label combinations and for field–code–label combinations where documented. Report the number of fields with labels alongside the scores. Keep these whole-file measures separate from prior input counts.

Compare both complete variable profiles once per round with a reference, including columns absent from the previous do file. Match renames before identifying additions. AI reviews only new or materially changed columns using profiles and codebook metadata. Include GLD variables previously left empty or built from proxies. A reviewer must resolve uncertain cases before approval.

For example, if the agency adds q17 about family work to its employment measure, check whether it identifies eligible workers missed by the prior employed block. Compare both versions on current records and document who changes classification and why. Apply the GLD definition. If the mapping changes, revalidate every dependent output, including labor force status where applicable.

```mermaid
flowchart TD
  IN(["Every round with a reference"]) --> Match["Compare complete inventories across rounds<br/>Match renamed columns and flag recodes"]
  Match --> Any{"New or materially changed columns?"}
  Any -->|No| Resume
  Any -->|Yes| Find["Use profiles and codebooks to link candidates<br/>to GLD definitions, including gaps and proxies"]
  Find --> Fit{"Does the candidate add information<br/>required by GLD or improve accuracy?"}
  Fit -->|Duplicate or irrelevant| Resume
  Fit -->|Uncertain| Human["Hold for human review<br/>Document the decision"]
  Human -->|No improvement| Resume
  Human -->|Relevant| Compare
  Fit -->|Potential improvement| Compare["Compare the prior and proposed mappings<br/>on current records against the GLD definition"]
  Compare --> Better{"Does the evidence support a change?"}
  Better -->|No| Resume(["Continue the original decision<br/>for this variable"])
  Better -->|Unclear| Review{"After review, approve the change?"}
  Review -->|Yes| Change
  Review -->|No| Resume
  Better -->|Yes| Change(["Re-harmonize only the affected variable<br/>Revalidate all dependent outputs"])

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,Resume,Change stage
  class Match,Find,Human,Compare action
  class Any,Fit,Better,Review decision
```

## 3B. Flag and document changes

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/03b-flag-and-document-changes.mmd)

Use the [consolidated change table](#what-can-change-between-survey-rounds) for every change, including those that leave the code untouched. Keep one internal register entry per change with the survey rounds, affected variables or survey-wide scope, previous and current rules, evidence, harmonization action, flag, destinations and review status. Update the entry if testing reveals another effect.

A category recode goes on the variable card. A change in eligibility belongs in both Country Survey Details and the caveats table. A missing-value rule still needs testing even when it requires no extra note. If no changes are found, record that the comparison is complete and proceed to review.

```mermaid
flowchart TD
  Start(["Every round with a reference or new findings"]) --> Compare["Compare source profiles and codebooks<br/>Review methods, coverage and weights"]
  Compare --> Register["Record each change and its evidence<br/>in the internal change register"]
  Register --> Flag{"Does the change table<br/>call for a flag?"}
  Flag -->|No| Log["Keep the entry without an extra note"]
  Flag -->|Yes| Dest["Use every destination listed for this change"]
  Dest --> Card["Variable card<br/>Explain category mappings"]
  Dest --> Caveat["Caveats table<br/>Explain effects on comparisons"]
  Dest --> Survey["Country Survey Details<br/>Describe survey methods and reporting periods"]
  Dest --> Code["Do-file note<br/>Explain coding choices such as pay units"]
  Card --> Check
  Caveat --> Check
  Survey --> Check
  Code --> Check
  Log --> Check["Check each entry against the final code<br/>and all required notes"]
  Check --> Review(["Review documentation with survey results"])

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class Start,Review stage
  class Compare,Register,Log,Dest,Check action
  class Flag,Card,Caveat,Survey,Code decision
```

## 4. The variable workflow

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/04-variable-workflow.mmd)

Start here for a new survey, a dropped round or an individual variable that needs a new mapping.

```mermaid
flowchart TD
  IN(["One GLD variable<br/>to harmonize"]) --> FX{"Is it the same for<br/>everyone, like the<br/>country code, or made<br/>from other GLD variables?"}
  FX -->|"no"| S1["Step 1a and 1b<br/>Make a shortlist of<br/>source columns<br/>(chart 1)"]
  S1 --> ANY{"Is the shortlist<br/>empty?"}
  ANY -->|"no"| S1C["Step 1c and 1d<br/>Check the detail and<br/>choose the approach<br/>(charts 2 and 3)"]
  ANY -->|"yes"| NS["No source<br/>Search again<br/>(chart 4)"]
  NS -->|"the search<br/>finds something"| S1C
  S1C --> S2["Step 2<br/>Look for a second way<br/>and choose one<br/>(chart 5)"]
  S2 --> LATER
  NS -->|"nothing found:<br/>the variable<br/>stays empty"| LATER
  FX -->|"yes"| LATER["Steps 3 to 5<br/>Build the variable,<br/>check it, write it<br/>(chart 6)"]

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,LATER stage
  class S1,S1C,NS,S2 action
  class FX,ANY decision
```

## Chart 1. Step 1a and 1b: make the shortlist

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/05-step-1a-1b-shortlist.mmd)

Search the current variable inventory independently of the prior do file. A newly available column can qualify even if the earlier code never used it.

```mermaid
flowchart TD
  IN(["GLD variable and definition"]) --> Find["1a. Search current profiles and codebooks<br/>for relevant names, labels and categories"]
  Find --> Alt["Include new columns and possible derivations<br/>such as age from date of birth"]
  Alt --> Verify["1b. Verify each candidate in the data<br/>Check coverage, units and available codes"]
  Verify --> Found{"Any usable columns?"}
  Found -->|Yes| List(["Record candidates and evidence<br/>Continue to Step 1c"])
  Found -->|No| None(["Record gaps and confirm absence<br/>in chart 4"])

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,List,None stage
  class Find,Alt,Verify action
  class Found decision
```

## Chart 2. Step 1c and 1d: choose the approach

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/06-step-1c-1d-approach.mmd)

Compare available detail with GLD requirements, then choose direct copy, recoding or a combination of columns.

```mermaid
flowchart TD
  IN(["The shortlist"]) --> LVL{"1c. Is the data as detailed<br/>as GLD requires?<br/>For example 4 digits required,<br/>2 digits available"}
  LVL -->|"yes"| Q
  LVL -->|"no"| PROXY["Use the less detailed<br/>data, and record the<br/>detail that is lost"]
  PROXY --> Q{"1d. How many source<br/>columns are available?"}
  Q -->|"one"| FIT{"Do the answer codes<br/>already match the<br/>GLD codes?"}
  Q -->|"two or more"| PRE["The check before<br/>multi-column mapping<br/>(chart 3)"]
  PRE -.->|"one column, or a<br/>ready-made survey<br/>variable, is enough"| FIT
  FIT -->|"yes"| DC["Direct copy:<br/>take the answers<br/>as they are.<br/>For example age"]
  FIT -->|"no"| SR["Standardization:<br/>recode the survey codes<br/>to the GLD codes.<br/>For example marital"]
  PRE -->|"two or more<br/>are needed"| MQ["Multi-column mapping:<br/>combine the columns.<br/>For example lstatus"]

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,DC,SR,MQ stage
  class PROXY,PRE action
  class LVL,Q,FIT decision
```

## Chart 3. Check multiple source columns

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/07-check-before-multi-question-mapping.mmd)

Use profiles, codebooks and microdata to check coverage and eligibility. Document gaps and conflicts.

```mermaid
flowchart TD
  IN(["Multiple candidate columns"]) --> Role["Separate substantive inputs from filters<br/>Keep filters as dependencies"]
  Role --> One{"Can one source supply<br/>the entire GLD variable?"}
  One -->|Yes| Back(["Use the single source in chart 2"])
  One -->|No| Check["Check required components, population,<br/>units and reference period against GLD"]
  Check --> Data{"Do records follow the documented<br/>eligibility and skip rules?"}
  Data -->|No or unclear| Gap["Record conflicts, affected counts<br/>and any gaps in coverage"]
  Data -->|Yes| Out
  Gap --> Out(["Combine supported inputs<br/>Document any limitations"])

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,Back,Out stage
  class Role,Check,Gap action
  class One,Data decision
```

## Chart 4. Confirm that no source exists

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/08-confirm-no-source.mmd)

Repeat the search for common variables before recording an empty output.

```mermaid
flowchart TD
  IN(["Empty shortlist"]) --> L{"Common GLD variable<br/>on the owner’s list?"}
  L -->|Yes| P["Search all profiles, codebooks<br/>and data files again"]
  P --> F{"Usable source found?"}
  F -->|Yes| Back(["Verify the candidate in chart 1"])
  F -->|No| Miss
  L -->|No| Miss(["Leave the variable empty<br/>Record reasons and sources searched"])

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,Back,Miss stage
  class P action
  class L,F decision
```

## Chart 5. Compare the ways and choose one

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/09-compare-the-ways.mmd)

Rank alternatives by the GLD definition and observed results.

```mermaid
flowchart TD
  IN(["The approach<br/>from step 1"]) --> LIST["List the other ways that<br/>step 1 found. For example<br/>age from the date of birth"]
  LIST --> ANY{"Is there a<br/>second way?"}
  ANY -->|"no"| KEEP(["Keep the<br/>first way"])
  ANY -->|"yes"| A1["On paper: check<br/>each way against the<br/>GLD definition: who is<br/>covered, the reference<br/>period and the codes"]
  A1 --> A2{"How many ways pass<br/>the paper check?"}
  A2 -->|"none"| MIS(["Keep the step 1 way,<br/>and record the<br/>mismatch"])
  A2 -->|"one"| WIN
  A2 -->|"two or more"| B1["On the data:<br/>build each way"]
  B1 --> B2{"Do the ways give the<br/>same value for 99% of<br/>people, overall and in<br/>each GLD category?"}
  B2 -->|"yes"| B3["Choose the<br/>simplest way"]
  B2 -->|"no"| B4["Choose in this order:<br/>1. more people covered<br/>2. closer to the<br/>official figures<br/>3. fewer columns"]
  B3 --> WIN
  B4 --> WIN(["The chosen way. The<br/>other ways stay as checks,<br/>with the reason and<br/>the differences"])

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,KEEP,MIS,WIN stage
  class LIST,A1,B1,B3,B4 action
  class ANY,A2,B2 decision
```

## Chart 6. The later steps

[↑ Back to overview](#birds-eye-view) · [Mermaid source](diagrams/10-later-steps.mmd)

Build and validate each new block. Assemble all blocks with the current survey preamble and data paths, run the full do file and review all records before release. Whenever a mapping changes, follow the dependency list and rerun all affected outputs in order, including reused blocks.

Compare distributions, missingness and weighted indicators with prior rounds where populations and periods align. Explain breaks without forcing agreement. Record unavailable comparisons. Route unresolved findings back to the affected inputs, mapping and documentation. Rerun affected checks after revisions. Require human sign-off before release and archive the source versions, code, register, validation results and documentation together.

```mermaid
flowchart TD
  IN(["The chosen way, a fixed<br/>value, a calculation or<br/>an empty variable"]) --> WAIT["Step 3. Wait for the GLD<br/>variables that it needs.<br/>For example occup_isco<br/>needs lstatus"]
  WAIT --> RULE["Write the code<br/>for the variable"]
  RULE --> RUN["Run the code<br/>on the data"]
  RUN --> K1{"Step 4. Is the<br/>code right? Only GLD<br/>codes, only the right<br/>people, with correct skips<br/>and missing values for<br/>all source codes"}
  K1 -.->|"no: fix<br/>the code"| RULE
  K1 -->|"yes"| K2{"Does the result agree<br/>with related variables and<br/>the official figures?"}
  K2 -->|"yes"| OUT
  K2 -->|"no"| REC["Investigate and record the difference"]
  REC -->|Unresolved| RULE
  REC -->|Explained| OUT(["Step 5. Write the variable,<br/>its code and its record"])
  OUT --> Deps["Rerun and validate all dependent<br/>variables after a mapping change"]
  Deps -.->|"all the variables<br/>of the survey"| REV["Review all survey records<br/>and required documentation<br/>before release"]

  classDef stage fill:#17365D,stroke:#17365D,color:#FFFFFF
  classDef action fill:#DCE9F5,stroke:#466888,color:#182536
  classDef decision fill:#EFF1F4,stroke:#59636F,color:#202830
  class IN,OUT stage
  class WAIT,RULE,RUN,REC,Deps,REV action
  class K1,K2 decision
```
