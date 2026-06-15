from stedfesting.ml_model.npl import prosseser
import pandas as pd

FRITEKSTADRESSER: list[str] = [
    """c/o Statistisk sentralbyrå avd. Kongsvinger
    Jernbaneplassen 12""",
    """c/o COOP ØST SA, avd 2483 EXTRA KONGSVINGER
    Jernbanegata 6""",
    """Gate 1 120""",
    ]

def test_pipe():
    prosseser(pd.Series(FRITEKSTADRESSER))
    