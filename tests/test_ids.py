import pytest

from whisper.errors import InvalidId
from whisper.ids import ALPHABET, ID_LENGTH, MIN_PREFIX, check_ref, new_id, normalize_ref


def test_the_alphabet_is_crockford_without_i_l_o_u():
    assert ALPHABET == "0123456789abcdefghjkmnpqrstvwxyz"
    assert (ID_LENGTH, MIN_PREFIX) == (6, 3)


def test_new_ids_are_six_distinct_alphabet_chars():
    ids = {new_id() for _ in range(1000)}
    assert len(ids) == 1000
    assert all(len(i) == ID_LENGTH and set(i) <= set(ALPHABET) for i in ids)


def test_normalize_ref_trims_lowercases_and_drops_one_hash():
    assert normalize_ref("  #JD3  ") == "jd3"
    assert normalize_ref("jd3") == "jd3"


def test_check_ref_accepts_a_three_to_six_char_prefix():
    assert check_ref("#Jd3") == "jd3"
    assert check_ref("jd3k9x") == "jd3k9x"


@pytest.mark.parametrize("bad", ["", "jd", "jd3k9x1", "jd3!", "jdi", "#"])
def test_check_ref_rejects_what_cannot_be_an_id(bad):
    with pytest.raises(InvalidId):
        check_ref(bad)
