"""Models package root."""

from .text_args import TextArgs
from .diagram_options import DiagramOptions, DiagramStyle
from .utils import method_cache, load_measurements
from .app_config import AppConfig
from .boundary_config import (
    BoundaryConfig,
    BoundaryCADConformance,
    ShapeType,
    ShapeCode,
    BoundaryType,
    BoundaryParam,
    LinkType,
    SurfaceBounds,
    ResolvedBoundaries,
    Position3D,
)
from .fluid_config import FluidConfig
from .fluid_body import FluidBody, FluidBodyType, FluidBodyTracker
from .coordinates import CoordinateSpace, CoordinateSystem, SpatialPose
from .wiring import (
    PinSide,
    PinModel,
    Pin,
    PinListModel,
    PinList,
    LabelModel,
    FootprintModel,
    NetModel,
    Wiring,
    TruthTableState,
    TruthTableRowModel,
    TruthTableModel,
)
from .material import MaterialModel, MaterialsModel
from .pcb import (
    BoardType,
    LayerType,
    StackupLayerModel,
    StackupModel,
    DifferentialPairModel,
    NetClassModel,
    BgaFanoutModel,
    FlexZoneModel,
    ElectrodeType,
    ElectrodeShape,
    CapacitiveElectrodeModel,
    AssemblyTestStepModel,
    AssemblyTestModel,
    PCBMaterialModel,
    PCBMaterialsModel,
    PCBDesignRulesModel,
    RuleSeverity,
    RuleSeveritiesModel,
    PCBConfig,
    SilkscreenTextModel,
    SilkscreenGraphicModel,
    SchematicLayoutModel,
    SchematicSheetModel,
    PinSideDef,
    resolve_subassembly_pcb_config,
)
from .simulation import (
    FlyingProbeReportModel,
    FlyingProbeStepReportModel,
    MetricsDict,
    SetupSimulationFn,
    SimulateHookFn,
    SimulationStepResult,
    StepSimulationFn,
)
from .scope import (
    ScopeAnnotationModel,
    ScopeMarkupModel,
    ScopeProjectModel,
    ScopeTargetBugRequest,
    ScopeTargetModel,
)
from .bot_review import (
    FIRMWARE_PERSONA,
    HARDWARE_PERSONA,
    BotPersonaConfigModel,
    BotRunResultModel,
    DiffChunkModel,
    DocCompatibilityIssueModel,
    DocRuleMode,
    DocRuleSectionModel,
    FileSuppressionsModel,
    LLMReviewBackend,
    ParsedDocDirectiveModel,
    RawBotFindingModel,
    resolve_bot_persona,
)
