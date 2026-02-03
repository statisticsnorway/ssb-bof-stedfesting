import pandas as pd

from stedfesting.utvelgelse import kontrolert_stratifisert_utvelging

test_df = pd.DataFrame({"A": list("aaaabb"), "B": [1, 2, 3, 5, 6, 7]})


def test_utvelging_2():
    r = kontrolert_stratifisert_utvelging(test_df, ["A"], 2)
    rv = r["A"].value_counts()
    assert rv.sum() == 2
    assert rv.at["a"] >= 1

def test_utvelging_3():
    r = kontrolert_stratifisert_utvelging(test_df, ["A"], 3)
    rv = r["A"].value_counts()
    assert rv.at["a"] == 2
    assert rv.at["b"] == 1
