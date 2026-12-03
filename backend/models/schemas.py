from pydantic import BaseModel, ConfigDict, EmailStr, Field
from typing import Optional, List, Dict, Any, Literal
from datetime import datetime
from enum import Enum
from typing import Literal

# ============= User Schemas =============
class UserCreate(BaseModel):
    username: str
    email: EmailStr
    password: str = Field(..., min_length=6)

class UserLogin(BaseModel):
    email: EmailStr
    password: str

from uuid import UUID

class UserResponse(BaseModel):
    id: UUID
    username: str
    email: str
    created_at: datetime

    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    token_type: str

class TokenData(BaseModel):
    email: Optional[str] = None

# ============= Dataset Schemas =============
class DatasetUploadResponse(BaseModel):
    dataset_id: str
    name: str
    message: str

class DatasetMetadata(BaseModel):
    id: UUID
    user_id: Optional[UUID]
    name: str
    file_path: str
    schema_json: Optional[str]
    transformations: Optional[str]
    measures: Optional[str]
    uploaded_at: datetime

    class Config:
        from_attributes = True

class ColumnProfile(BaseModel):
    name: str
    dtype: str
    missing_count: int
    missing_percentage: float
    unique_count: int
    sample_values: List[Any]

class NumericColumnProfile(ColumnProfile):
    mean: Optional[float] = None
    median: Optional[float] = None
    std: Optional[float] = None
    min: Optional[float] = None
    max: Optional[float] = None
    q25: Optional[float] = None
    q75: Optional[float] = None

class DataQualityIssue(BaseModel):
    issue_type: str
    code: str
    severity: str
    scope: str
    column: Optional[str] = None
    affected_count: int
    affected_percentage: Optional[float] = None
    affected_unit: str
    detection_method: str
    explanation: str
    message: str
    supporting_statistics: Dict[str, Any] = Field(default_factory=dict)

class DataProfileResponse(BaseModel):
    dataset_id: str
    view: Optional[str] = None
    total_rows: int
    total_columns: int
    columns: List[Dict[str, Any]]
    numeric_columns: List[str]
    categorical_columns: List[str]
    date_columns: List[str]
    file_size_bytes: int = 0
    estimated_memory_bytes: int = 0
    memory_estimate_method: Optional[str] = None
    statistics_scope: Optional[str] = None
    column_type_counts: Dict[str, int] = Field(default_factory=dict)
    boolean_columns: List[str] = Field(default_factory=list)
    text_columns: List[str] = Field(default_factory=list)
    potential_identifier_columns: List[str] = Field(default_factory=list)
    constant_columns: List[str] = Field(default_factory=list)
    high_cardinality_columns: List[str] = Field(default_factory=list)
    missing_value_count: int = 0
    missing_value_percentage: Optional[float] = None
    duplicate_row_count: int = 0
    duplicate_row_percentage: Optional[float] = None
    complete_row_count: int = 0
    incomplete_row_count: int = 0
    data_quality: Dict[str, Any] = Field(default_factory=dict)
    potential_issues: List[DataQualityIssue] = Field(default_factory=list)
    column_pagination: Dict[str, Any] = Field(default_factory=dict)

# ============= Query Schemas =============
class AggregationType(str, Enum):
    SUM = "sum"
    AVG = "avg"
    COUNT = "count"
    MIN = "min"
    MAX = "max"
    MEDIAN = "median"
    STD = "std"

class FilterCondition(BaseModel):
    column: str
    operator: str  # eq, ne, gt, lt, gte, lte, in, between
    value: Any

class AggregationRequest(BaseModel):
    column: str
    function: AggregationType

class SortOrder(str, Enum):
    ASC = "asc"
    DESC = "desc"

class SortRequest(BaseModel):
    column: str
    order: SortOrder = SortOrder.ASC

class QueryRequest(BaseModel):
    filters: Optional[List[FilterCondition]] = []
    group_by: Optional[List[str]] = []
    aggregations: Optional[List[AggregationRequest]] = []
    sort_by: Optional[List[SortRequest]] = []
    limit: Optional[int] = 1000
    # Add support for Histogram
    is_histogram: Optional[bool] = False
    histogram_bins: Optional[int] = 10

class QueryResponse(BaseModel):
    data: List[Dict[str, Any]]
    total_rows: int
    columns: List[str]

# ============= Chart Schemas =============
class ChartType(str, Enum):
    BAR = "bar"
    LINE = "line"
    PIE = "pie"
    SCATTER = "scatter"
    HEATMAP = "heatmap"
    TABLE = "table"
    KPI = "kpi"
    HISTOGRAM = "histogram"
    AREA = "area"
    DUAL_AXIS = "dual_axis"
    FUNNEL = "funnel"

class ChartRequest(BaseModel):
    x_column: Optional[str] = None
    y_column: Optional[str] = None
    category_column: Optional[str] = None
    value_column: Optional[str] = None
    aggregation: Optional[AggregationType] = AggregationType.SUM
    filters: Optional[List[FilterCondition]] = []
    limit: Optional[int] = 20

class ChartDataset(BaseModel):
    label: str
    data: List[Any]
    backgroundColor: Optional[List[str]] = None
    borderColor: Optional[str] = None

class ChartResponse(BaseModel):
    chart_type: str
    labels: List[str]
    datasets: List[ChartDataset]
    options: Optional[Dict[str, Any]] = {}

# ============= Report Schemas =============
class ReportFormat(str, Enum):
    CSV = "csv"
    PDF = "pdf"

class ReportRequest(BaseModel):
    report_type: str  # pdf, png, etc.
    format: ReportFormat
    include_charts: Optional[bool] = False
    chart_configs: Optional[List[ChartRequest]] = []
    filters: Optional[List[FilterCondition]] = []

class ReportResponse(BaseModel):
    report_id: str
    report_type: str
    file_path: str
    created_at: datetime


class ReportComponent(BaseModel):
    id: str
    type: Literal["heading", "text", "kpi", "chart", "table", "statistics", "findings", "page_break", "methodology", "data_quality"]
    title: Optional[str] = Field(default=None, max_length=160)
    text: Optional[str] = Field(default=None, max_length=12000)
    chart: Optional[Dict[str, Any]] = None
    columns: Optional[List[str]] = None


class ReportGenerateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)
    description: Optional[str] = Field(default=None, max_length=1000)
    report_type: str = Field(default="custom_business", max_length=80)
    audience: str = Field(default="business_analysts", max_length=80)
    detail_level: Literal["brief", "standard", "comprehensive"] = "standard"
    business_purpose: Optional[str] = Field(default=None, max_length=500)
    confidentiality: Optional[str] = Field(default=None, max_length=80)
    format: Literal["pdf", "xlsx", "csv"]
    source_type: Literal["dashboard", "dataset"] = "dataset"
    dashboard_id: Optional[str] = None
    dataset_id: Optional[str] = None
    dataset_view: Literal["original", "transformed"] = "transformed"
    orientation: Literal["portrait", "landscape"] = "portrait"
    theme: str = Field(default="Corporate Light", max_length=80)
    custom_colors: Optional[Dict[str, str]] = None
    company_name: Optional[str] = Field(default=None, max_length=120)
    author: Optional[str] = Field(default=None, max_length=120)
    logo_data: Optional[str] = Field(default=None, max_length=700_000)
    reporting_period: Optional[Dict[str, str]] = None
    filters: List[Dict[str, Any]] = Field(default_factory=list, max_length=50)
    include_dashboard_filters: bool = True
    date_field: Optional[str] = Field(default=None, max_length=160)
    components: List[ReportComponent] = Field(default_factory=list, max_length=60)


class ChartConfig(BaseModel):
    model_config = ConfigDict(extra="allow")

    id: Optional[int] = None
    version: int = 1
    chart_type: str = "bar"
    x_axis: Optional[str] = None
    y_axis: Optional[str] = None
    aggregation: str = "sum"
    sub_group: Optional[str] = None
    secondary_y_axis: Optional[str] = None
    is_stacked: Optional[bool] = False
    bins: Optional[int] = 10  # For Histogram
    dataset_view: str = "transformed"
    objective: Optional[str] = None
    title: Optional[str] = None
    subtitle: Optional[str] = None
    filters: Optional[List[Dict[str, Any]]] = None
    sort_order: Optional[str] = None
    top_n: Optional[int] = None
    date_granularity: Optional[str] = None
    size_field: Optional[str] = None
    tooltip_fields: Optional[List[str]] = None
    format: Optional[Dict[str, Any]] = None
    palette: Optional[str] = None
    colors: Optional[Dict[str, str]] = None
    styling: Optional[Dict[str, Any]] = None
    axes: Optional[Dict[str, Any]] = None
    legend: Optional[Dict[str, Any]] = None
    data_labels: Optional[Dict[str, Any]] = None
    reference_line: Optional[Dict[str, Any]] = None
    conditional_formatting: Optional[Dict[str, Any]] = None
    stage_order: Optional[List[str]] = None


class VisualizationRequest(BaseModel):
    model_config = ConfigDict(extra="allow")

    version: int = 1
    chart_type: str
    dataset_view: str = "transformed"
    x_axis: Optional[str] = None
    y_axis: Optional[str] = None
    series: Optional[str] = None
    secondary_y_axis: Optional[str] = None
    size_field: Optional[str] = None
    aggregation: str = "sum"
    secondary_aggregation: str = "sum"
    filters: List[Dict[str, Any]] = Field(default_factory=list)
    sort_order: str = "desc"
    top_n: int = Field(default=20, ge=1, le=500)
    limit: int = Field(default=500, ge=1, le=5000)
    date_granularity: Optional[str] = None
    bins: int = Field(default=20, ge=5, le=100)
    stage_order: Optional[List[str]] = None
    target_field: Optional[str] = None
    colors: Optional[Dict[str, str]] = None
    settings: Dict[str, Any] = Field(default_factory=dict)

class DashboardCreate(BaseModel):
    name: str
    dataset_id: str
    filters: Optional[Dict]
    charts: List[ChartConfig]
    layout: Optional[Dict]


class DashboardRecommendationRequest(BaseModel):
    dataset_view: str = "transformed"
    industry: str = "general_business"
    industry_label: Optional[str] = Field(default=None, max_length=80)
    purpose: str = "executive_management"
    objectives: List[str] = Field(default_factory=list)
    audience: str = "senior_management"
    audience_label: Optional[str] = Field(default=None, max_length=80)
    detail: str = "balanced"
    layout: str = "recommended"
    theme: str = "Corporate Light"

# ============= Data Prep & Modeling Schemas =============
class TransformationStep(BaseModel):
    type: str  # rename, drop, type_convert, filter, sort, derived_column
    params: Dict[str, Any]
    id: Optional[str] = None
    description: Optional[str] = None

class DatasetTransformUpdate(BaseModel):
    transformations: List[TransformationStep]

class MeasureDefinition(BaseModel):
    name: str
    formula: str  # e.g., "SUM(Sales) / SUM(Quantity)" or simple field ref
    category: Optional[str] = "General"
    description: Optional[str] = None

class DatasetMeasuresUpdate(BaseModel):
    measures: List[MeasureDefinition]
    view: Literal["original", "transformed"] = "transformed"
