"""Offline domain scoring for investors: a catalogue of 100+ parameters and a score from 0 to 100."""
from .engine import Score, proper, score_domain, score_many, split_domain, valid
from .factors import FACTORS, FACTOR_BY_ID, PILLARS

__all__ = ["FACTORS", "FACTOR_BY_ID", "PILLARS", "Score", "proper", "score_domain", "score_many", "split_domain", "valid"]
