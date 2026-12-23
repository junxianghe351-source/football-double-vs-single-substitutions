# One or two substitutions at a stoppage? Net open-play final-third entries after the restart in elite football under the five-substitute rule

## What this repository reproduces

We compared second-half stoppages at which a team made one or two tactical outfield substitutions. For each team at a stoppage we counted completed open-play passes and carries into the final third over the 15 minutes after the restart. We subtracted the opposing team’s entries over the same period. The primary estimate compares double with single substitutions in match situations with overlapping measured characteristics. This observational comparison describes an association. The result cannot tell a coach how the same match would have unfolded after a different decision.

The two commands in step 3 rebuild the primary analysis, including the whole-match bootstrap. To inspect the reported estimates without downloading any match records, open [Appendix A](Appendix_A_Original_Statistical_Output.txt), find block **A35** and read the row labelled **Y**. Its difference is double minus single in net entries per team stoppage.

## Data and attribution

The data source is **StatsBomb (Hudl StatsBomb Open Data)**. Obtain the records from the [upstream repository at the study revision](https://github.com/statsbomb/open-data/tree/4b73468fc5b0f1950f9f66fada70ad3a4f9327cb). The fixed Git commit is `4b73468fc5b0f1950f9f66fada70ad3a4f9327cb`. The [StatsBomb Public Data User Agreement](https://github.com/statsbomb/open-data/blob/4b73468fc5b0f1950f9f66fada70ad3a4f9327cb/LICENSE.pdf) and repository terms apply. Review them before using the records. Name StatsBomb as the data source and use its logo as specified in the [upstream attribution instructions](https://github.com/statsbomb/open-data/blob/4b73468fc5b0f1950f9f66fada70ad3a4f9327cb/README.md) when sharing analyses.

The original data and row-level analysis files are excluded from this repository. Keep the checkout and any generated private files in sibling directories outside this repository.

## Reproduce the primary analysis

### 1. Check the environment

The validation machine used macOS 27.3 (arm64), Python 3.13.14, Apple clang version 21.0.0 with C++17, R 4.6.1, data.table 1.18.6.1 and splines 4.6.1. The preparation program uses the Python standard library and builds a temporary macOS dynamic library with `/usr/bin/clang++`. Use macOS with the compiler tools installed. We used Git 2.54.0 and the R linear algebra library `libRblas.0.dylib`. The reader requires Git, Rscript, the R package data.table and the standard R package splines. Other operating systems have not been tested.

### 2. Check out the exact data revision

Run these commands from the directory containing this README in a fresh workspace. A full checkout can be large. Ensure sufficient free disk space. The printed revision must match the commit above.

```sh
umask 077
git clone --no-checkout https://github.com/statsbomb/open-data.git ../football-input
git -C ../football-input checkout --detach 4b73468fc5b0f1950f9f66fada70ad3a4f9327cb
git -C ../football-input rev-parse HEAD
```

The [competition list](competition_seasons.csv) specifies 13 editions. For a sparse checkout, include the 13 lists at `data/matches/<competition_id>/<season_id>.json`. Each listed match needs both `data/events/<match_id>.json` and `data/lineups/<match_id>.json`, for a total of 1,141 event files and 1,141 line-up files. Keep the complete fixture lists. Matches without retained observations still enter the resampling frame. The scripts expect an unmodified checkout and a new private output directory.

### 3. Prepare the private inputs and run R

```sh
umask 077
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 VECLIB_MAXIMUM_THREADS=1
python3 -B primary/prepare.py ../football-input ../football-private
Rscript --vanilla primary/primary.R ../football-private
```

[Input preparation](primary/prepare.py) reconstructs stoppages, restarts and eligibility. It checks 1,141 indexed fixtures and retains 1,570 of 1,590 eligible team stoppages after excluding sparse strata. It measures the outcome for retained observations and creates two private files.

| File | Unit | Expected contents |
| --- | --- | --- |
| `frame.csv` | Match | 1,089 eligible matches, including 226 without a retained observation |
| `primary.csv` | Team at one stoppage | 1,570 observations from 863 matches in 23 strata, 869 singles and 701 doubles |

Keep both files private. Do not commit or distribute them. Leave both files in their original order. To repeat preparation, select a new private directory and use it in both commands.

[The R program](primary/primary.R) estimates the probability of a double substitution with separate stratum intercepts and penalised slopes. It normalises overlap weights within each group and stratum, then combines stratum differences using the overlap mass. The bootstrap samples whole matches within each competition and season. It repeats preprocessing and estimation for each of 5,000 draws with seed `20261217` and the L’Ecuyer-CMRG generator. The 95% interval uses the 2.5th and 97.5th percentiles (R quantile type 7). The program prints the results after all draws have run. The validation run of the release R script took 17.0 minutes on the test machine.

## Validation record

On 23 December 2026 we verified the primary computation using the study’s **local read-only snapshot**. A direct Git checkout reached the pinned commit and downloaded the 13 match lists. The bulk transfer of event and line-up files timed out. For this test a local driver replaced only the Git input checks and directory selection. Both preparation runs used the reader’s processing loop and measurement functions. We ran each R version from the command line as supplied. This test verifies computation from the pinned data. Full acquisition through Git remains unverified.

We checked all 2,295 local files against the frozen SHA-256 inventory and the Git object identifiers in the retrieved tree for the pinned commit. All matched. The original and release versions of the preparation code produced byte-identical private input files. All 5,445,000 match-by-draw frequencies agreed with the archived resampling matrix.

The first reader run sorted observations by local text identifiers. Its estimate differed from the archived estimate by `-4.182888E-11`, exceeding our absolute tolerance of `1e-12`. The original analysis used private row identifiers. We compared public sorting rules using the archived design probabilities, excluding the outcome from that comparison. The release sorts by competition, season, substitution opportunity and group, retaining preparation order within ties. This restored the original fit to floating-point precision without disclosing the identifiers. The model, solver, convergence thresholds and match resampling are unchanged.

We then repeated all 5,000 draws with the release script. The table shows the output from this second run.

| Output | Release run | Appendix A, rounded to six places |
| --- | ---: | ---: |
| Double minus single | +0.88441453507585466 | +0.884415 |
| Lower 95% limit | 0.39795519852692746 | 0.397955 |
| Upper 95% limit | 1.39018997804102162 | 1.390190 |
| Valid draws | 5,000 | 5,000 |

The point estimate differs from the archived value `+0.884414535075853` by `1.66E-15`. The corresponding signed differences for the lower and upper limits are `-1.34232654E-9` and `1.62E-15`. All three results agree at six decimal places. Changing the observation order can affect floating-point sums and the iteration at which a fit stops. For one draw used to interpolate the lower limit, the release order triggered the existing BFGS fallback. In the archived order, Newton’s method converged directly. Both fits met their specified convergence criteria.

Compare the sample counts and number of valid draws first. If an estimate differs at reported precision, check the commit, match order, environment and any failure messages before interpreting the output.

## Other files and limits

- [Output index](aggregate_output_index.csv) locates 44 aggregate tables and two numerical verification reports in [Appendix A](Appendix_A_Original_Statistical_Output.txt). The appendix is byte-identical to the manuscript supplement. The last block records historical checks on the study archive. Its commands refer to that archive and are outside the reader workflow.
- [Statistical syntax](Statistical_Syntax_v2.txt) documents the original analysis, including the sensitivity analyses. The 15 listings depend on additional locally derived inputs. They are provided for inspection. The runnable workflow above covers the primary analysis only. Supplements S1–S5 describe the sensitivity analyses and their limitations. S7e was unavailable, and the live-play rate pertains to a selected subset.
- The `primary/` directory contains the Python, C++ and R files. No change to the estimand, outcome or resampling specification was made for this release.

## Licensing

See [LICENSE](LICENSE). The original analysis code uses the MIT License. The authors’ original documentation and aggregate results are available under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Neither licence applies to the provider’s data or branding. When reusing material, credit the study authors, identify this title and the repository revision, link to the applicable licence and describe changes.
