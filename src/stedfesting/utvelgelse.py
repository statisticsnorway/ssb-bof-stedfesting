from collections.abc import Iterable, Iterator
from itertools import product
import random
from typing import cast
import numpy.typing as npt
from random import sample
import pandas as pd
import numpy as np


def _indekser_til_boolsk(indekser: Iterable[int], n: int) -> npt.NDArray[np.bool_]:
    bools = np.full(n, False, dtype=np.bool_)
    for ind in indekser:
        bools[ind] = True
    return bools


def _tilfeldig_m_av_n_sanne(n: int, m: int) -> npt.NDArray[np.bool_]:
    indekser = sorted(sample(range(n), m))
    return _indekser_til_boolsk(indekser, n)


def bytt_2(bolsk_array: npt.NDArray[np.bool_]) -> Iterator[npt.NDArray[np.bool_]]:
    indekser_sanne: list[int] = []
    indekser_usanne: list[int] = []

    for i, bolsk in enumerate(bolsk_array):
        if bolsk:
            indekser_sanne.append(i)
        else:
            indekser_usanne.append(i)

    for bytte_sann, bytte_usann in product(indekser_sanne, indekser_usanne):
        ombyttet = bolsk_array.copy()
        ombyttet[bytte_sann] = False
        ombyttet[bytte_usann] = True

        yield ombyttet


def vurder_bytter(
    rundes_opp: pd.Series,
    variabler: pd.DataFrame,
    alltid_med: pd.Series,
    a_unike_totalt: int | None = None,
    a_unike_beste: int | None = None,
) -> pd.Series:
    """Justerer avrundingen, rekursivt, inntil alle eksempler på alle variabler er med i utvalget, eller beste løsning er funnet"""

    if a_unike_totalt is None:
        a_unike_totalt = cast(int, variabler.nunique(axis=0).sum())

    if a_unike_beste is None:
        a_unike_beste = cast(
            int, variabler.loc[alltid_med | rundes_opp].nunique(axis=0).sum()
        )

    if a_unike_beste == a_unike_totalt:
        return rundes_opp

    rundes_opp_beste = rundes_opp

    for ny in bytt_2(rundes_opp.to_numpy()):

        rundes_opp_ny = pd.Series(ny, rundes_opp.index)
        a_unike_ny = variabler.loc[alltid_med | rundes_opp_ny].nunique(axis=0).sum()

        if a_unike_ny > a_unike_beste:
            a_unike_beste = a_unike_ny
            rundes_opp_beste = pd.Series(ny, rundes_opp.index)

            try:
                rundes_opp_beste = vurder_bytter(
                    rundes_opp_beste, variabler, alltid_med, a_unike_beste
                )
            except ValueError:
                continue
            except RecursionError:
                break

    return rundes_opp_beste


def kontrolert_stratifisert_utvelging(
    df: pd.DataFrame, variabler: list[str], størrelse: int, seed: int = 42
) -> pd.DataFrame:
    """Proposjonal stratifsert utvelgelse, som sørger for at utvalget blir nøyaktig like stort som oppgitt.

    Små grupper kan droppes i utvalget."""
    utvalgsprosent = størrelse / len(df)
    strata_størrelser = df.groupby(variabler).size()
    utvalgsstørelser = strata_størrelser * utvalgsprosent
    kan_rundes = pd.Series(
        ~np.isclose(utvalgsstørelser % 1, 0.0), index=utvalgsstørelser.index
    )
    alltid_med = utvalgsstørelser > 1

    utvalgsstørelser = pd.Series(
        np.floor(utvalgsstørelser), index=utvalgsstørelser.index
    ).astype(pd.Int64Dtype())
    antall_ekstra = størrelse - utvalgsstørelser.sum()

    if antall_ekstra:
        random.seed(seed)
        rundes_opp = pd.Series(
            _tilfeldig_m_av_n_sanne(n=kan_rundes.sum(), m=antall_ekstra),
            index=kan_rundes.index[kan_rundes],
        )

        rundes_opp = vurder_bytter(
            rundes_opp, strata_størrelser.index.to_frame(), alltid_med
        )

        utvalgsstørelser += rundes_opp

    assert utvalgsstørelser.sum() == størrelse

    def _strata_utvalg(df: pd.DataFrame) -> pd.DataFrame:
        gruppe = tuple(df[variabler].iloc[0])
        utvalgsstørrelse = utvalgsstørelser.at[gruppe]
        return df.sample(n=utvalgsstørrelse, random_state=seed)

    return df.groupby(variabler, as_index=False).apply(_strata_utvalg)
