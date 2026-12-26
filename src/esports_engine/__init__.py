"""Research-only components for an esports prediction-market engine.

The package deliberately keeps the sports model and the market execution layer
separate.  A caller first produces ``p_game`` from game data, then passes that
frozen estimate to :mod:`esports_engine.decision`.

Nothing in this package places live orders.  The execution implementation is a
paper simulator intended for validation and monitoring.
"""

from .ratings import EloModel, EloRatingModel, GlickoRatingModel, PlayerRosterRatingModel
from .models import (
    GameOnlyEnsemble,
    GradientBoostedStumpModel,
    HierarchicalBayesianLogisticModel,
    MarketSnapshot,
    MatchRecord,
    NumpyLogisticModel,
    validate_game_features,
)
from .calibration import (
    CalibratedProbabilityModel,
    ConformalProbabilityInterval,
    GateResult,
    IsotonicCalibrator,
    SelectivePredictionGate,
    calibration_metrics,
)
from .decision import Decision, DecisionEngine, MarketQuote, TransactionCosts
from .clients import KalshiClient, OpenDotaClient, PandaScoreClient, PolymarketClient, RiotDataDragonClient
from .rate_limit import RateLimiter
from .schemas import ApiPage, MarketContract, OrderBookLevel as ApiOrderBookLevel, OrderBookSnapshot as ApiOrderBookSnapshot, SourceRecord, TradeTick
from .security import UrlAllowlist, validate_url
from .evaluation import ReleaseGateReport, WalkForwardEvaluation, WalkForwardFold, assert_point_in_time, bootstrap_accuracy_ci, bootstrap_mean_ci, evaluate_release_gate, run_walk_forward, tournament_aware_walk_forward_folds, walk_forward_folds
from .ingest import IngestionError, collect_kalshi_markets, collect_kalshi_orderbooks, collect_opendota_match_details, collect_opendota_pro_matches, collect_pandascore_matches, collect_polymarket_events, collect_polymarket_orderbooks, write_jsonl
from .entities import Entity, EntityResolutionError, EntityResolver, normalize_alias
from .identity import RosterPeriod, RosterResolutionError, RosterTimeline
from .features import FeatureObservation, HistoricalFeatureBuilder, PointInTimeFeatureVector, TeamGameObservation, make_matchup_vector
from .feature_pipeline import FeatureBundle, FeaturePipelineError, GoldFeatureRecord, GoldFeatureStore, PointInTimeFeaturePipeline
from .historical import SettledMatch, load_settled_json, settled_rows_to_matches
from .ledger import PaperLedger, PaperLedgerRecord
from .contracts import ContractResolutionError, ContractResolver
from .alignment import MarketFixtureLink, MarketMatchLink, MatchAlignmentError, link_contract_to_fixture, link_contract_to_match
from .quality import QualityIssue, QualityReport, inspect_fixture_rows, inspect_market_rows, inspect_match_rows
from .fees import explicit_fee_per_share, polymarket_taker_fee_per_share
from .market_data import MarketDataNormalizationError, normalize_kalshi_orderbook, normalize_polymarket_orderbook, snapshot_to_market_quote, snapshot_to_binary_market_quote
from .series import best_of_series_probability
from .paper import PaperCandidate, PaperScanResult, PaperScanner
from .prediction_log import PredictionLogStore, PredictionRecord
from .slate import DailySlate, SlateMatch, SlateValidationError, build_daily_slate, contracts_and_fixtures_to_daily_candidates, contracts_to_daily_candidates
from .source_health import SourceHealthEvent, SourceHealthMonitor, SourceHealthSummary
from .readiness import DataReadinessAssessment
from .structured_data import FixtureBatchResult, NormalizationBatchResult, NormalizationIssue, NormalizedFixture, NormalizedGameRecord, StructuredDataError, normalize_opendota_match, normalize_opendota_pages, normalize_pandascore_fixture, normalize_pandascore_fixture_pages, normalize_pandascore_match, normalize_pandascore_pages
from .forecast import ForecastError, ForecastResult, PreMatchForecaster, TitleModelContract, TitleModelRegistry
from .workflow import DailyPredictionWorkflow, SlateForecastRun
from .prospective import ProspectiveRunManifest, ProspectiveRunStore
from .collector_audit import CollectorAuditStore, CollectorRejection, CollectorRunRejected, CollectorRunResult
from .backtest import (
    BookLevel,
    BacktestConfig,
    OrderBookSnapshot,
    PaperBacktestResult,
    PaperEvent,
    PaperBacktester,
    PaperTrade,
)

__all__ = [
    "CollectorAuditStore",
    "CollectorRejection",
    "CollectorRunRejected",
    "CollectorRunResult",
    "BookLevel",
    "BacktestConfig",
    "ApiPage",
    "ApiOrderBookLevel",
    "ApiOrderBookSnapshot",
    "CalibratedProbabilityModel",
    "ConformalProbabilityInterval",
    "ContractResolutionError",
    "ContractResolver",
    "MarketMatchLink",
    "MarketFixtureLink",
    "MatchAlignmentError",
    "link_contract_to_match",
    "link_contract_to_fixture",
    "Decision",
    "DecisionEngine",
    "EloRatingModel",
    "EloModel",
    "GlickoRatingModel",
    "PlayerRosterRatingModel",
    "GameOnlyEnsemble",
    "GradientBoostedStumpModel",
    "HierarchicalBayesianLogisticModel",
    "GateResult",
    "IsotonicCalibrator",
    "IngestionError",
    "Entity",
    "EntityResolutionError",
    "EntityResolver",
    "FeatureObservation",
    "FeatureBundle",
    "FeaturePipelineError",
    "GoldFeatureRecord",
    "GoldFeatureStore",
    "PointInTimeFeaturePipeline",
    "HistoricalFeatureBuilder",
    "KalshiClient",
    "MarketQuote",
    "MarketSnapshot",
    "MatchRecord",
    "NumpyLogisticModel",
    "OrderBookSnapshot",
    "PaperBacktestResult",
    "PaperLedger",
    "PaperLedgerRecord",
    "PaperEvent",
    "PaperBacktester",
    "PaperTrade",
    "PointInTimeFeatureVector",
    "TeamGameObservation",
    "PolymarketClient",
    "PandaScoreClient",
    "OpenDotaClient",
    "RiotDataDragonClient",
    "RateLimiter",
    "QualityIssue",
    "QualityReport",
    "ReleaseGateReport",
    "evaluate_release_gate",
    "MarketContract",
    "SourceRecord",
    "SettledMatch",
    "TradeTick",
    "TransactionCosts",
    "SelectivePredictionGate",
    "calibration_metrics",
    "validate_game_features",
    "UrlAllowlist",
    "validate_url",
    "normalize_alias",
    "RosterPeriod",
    "RosterResolutionError",
    "RosterTimeline",
    "make_matchup_vector",
    "collect_kalshi_markets",
    "collect_kalshi_orderbooks",
    "collect_polymarket_events",
    "collect_polymarket_orderbooks",
    "collect_pandascore_matches",
    "collect_opendota_pro_matches",
    "collect_opendota_match_details",
    "write_jsonl",
    "inspect_market_rows",
    "inspect_match_rows",
    "inspect_fixture_rows",
    "explicit_fee_per_share",
    "polymarket_taker_fee_per_share",
    "MarketDataNormalizationError",
    "normalize_kalshi_orderbook",
    "normalize_polymarket_orderbook",
    "snapshot_to_market_quote",
    "snapshot_to_binary_market_quote",
    "best_of_series_probability",
    "PaperCandidate",
    "PaperScanResult",
    "PaperScanner",
    "PredictionLogStore",
    "PredictionRecord",
    "DailySlate",
    "SlateMatch",
    "SlateValidationError",
    "build_daily_slate",
    "contracts_and_fixtures_to_daily_candidates",
    "contracts_to_daily_candidates",
    "SourceHealthEvent",
    "SourceHealthMonitor",
    "SourceHealthSummary",
    "DataReadinessAssessment",
    "NormalizedGameRecord",
    "NormalizedFixture",
    "FixtureBatchResult",
    "NormalizationBatchResult",
    "NormalizationIssue",
    "StructuredDataError",
    "normalize_opendota_match",
    "normalize_opendota_pages",
    "normalize_pandascore_match",
    "normalize_pandascore_fixture",
    "normalize_pandascore_fixture_pages",
    "normalize_pandascore_pages",
    "ForecastError",
    "ForecastResult",
    "PreMatchForecaster",
    "TitleModelRegistry",
    "TitleModelContract",
    "DailyPredictionWorkflow",
    "SlateForecastRun",
    "ProspectiveRunManifest",
    "ProspectiveRunStore",
    "WalkForwardFold",
    "WalkForwardEvaluation",
    "run_walk_forward",
    "assert_point_in_time",
    "bootstrap_mean_ci",
    "bootstrap_accuracy_ci",
    "walk_forward_folds",
    "tournament_aware_walk_forward_folds",
    "load_settled_json",
    "settled_rows_to_matches",
]
