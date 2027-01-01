"""Item A: the synthetic sample generator is byte-for-byte deterministic."""

from pathlib import Path

import pytest

from data.generate import generate

ROOT = Path(__file__).resolve().parents[1]


def tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in folder.rglob("*") if p.is_file()}


def test_regeneration_is_byte_identical(tmp_path):
    generate(tmp_path / "a")
    generate(tmp_path / "b")
    first, second = tree(tmp_path / "a"), tree(tmp_path / "b")
    assert first and first == second


def test_checked_in_samples_match_the_generator(tmp_path):
    samples = ROOT / "data" / "samples"
    if not samples.is_dir():
        pytest.skip("Samples not present")
    generate(tmp_path)
    assert tree(samples) == tree(tmp_path)
