from __future__ import annotations

from typing import Protocol

from .models import Advisory, Candle, Quote


class StrategyProvider(Protocol):
    def evaluate(self, quote: Quote, candles: list[Candle], **kwargs) -> Advisory: ...


class ModelProvider(Protocol):
    """Future models may observe in shadow mode but cannot alter beta advisories."""

    def observe(self, quote: Quote, candles: list[Candle], advisory: Advisory) -> dict: ...


class AdvisoryExplainer(Protocol):
    """Future explainers can rephrase reasons but cannot change plan fields."""

    async def explain(self, advisory: Advisory) -> str: ...
