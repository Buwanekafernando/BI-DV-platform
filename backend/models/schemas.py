from pydantic import BaseModel, EmailStr, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum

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


class ChartConfig(BaseModel):
    id: Optional[int] = None
    chart_type: str
    x_axis: str
    y_axis: str
    aggregation: str
    sub_group: Optional[str] = None
    secondary_y_axis: Optional[str] = None
    is_stacked: Optional[bool] = False
    bins: Optional[int] = 10  # For Histogram

class DashboardCreate(BaseModel):
    name: str
    dataset_id: str
    filters: Optional[Dict]
    charts: List[ChartConfig]
    layout: Optional[Dict]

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
