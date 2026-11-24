from sqlmodel import SQLModel, Field, JSON
from pydantic import BaseModel
import uuid as uuid_pkg
from enum import Enum
from datetime import datetime
from typing import Optional, List
from sqlalchemy import Column, String, JSON as JSONType, DateTime
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from typing import Dict, Any, Literal
from pydantic import field_serializer
from sqlalchemy import Column, String

class Publisher(BaseModel):
    name: Optional[str] = None
    url: Optional[str] = None
    mail: Optional[str] = None
    type: Optional[str] = None
    note: Optional[str] = None

class Temporal(BaseModel):
    startDate: Optional[str] = None
    endDate: Optional[str] = None

class TechnicalMetadata(BaseModel):
    datasetIdentifier: Optional[str] = None
    metadataUpdateDate: Optional[str] = None

class Distribution(BaseModel):
    title: Optional[str] = None
    accessURL: Optional[str] = None
    description: Optional[str] = None
    downloadURL: Optional[str] = None
    mediaType: Optional[str] = None
    format: Optional[str] = None
    byteSize: Optional[str] = None
    rights: Optional[str] = None
    license: Optional[str] = None
    documentation: Optional[str] = None

class DatasetMetadata(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    publisher: Optional[Publisher] = None
    contactPoint: Optional[str] = None
    theme: Optional[str] = None
    keyword: Optional[str] = None
    accessRights: Optional[str] = None
    license: Optional[str] = None
    conformsTo: Optional[str] = None
    language: Optional[str] = None
    spatial: Optional[str] = None
    temporal: Optional[Temporal] = None
    issued: Optional[str] = None
    modified: Optional[str] = None
    provenance: Optional[str] = None
    purpose: Optional[str] = None
    populationCoverage: Optional[str] = None
    updateFrequency: Optional[str] = None
    applicableLegislation: Optional[str] = None
    numberOfRecords: Optional[str] = None
    numberOfIndividuals: Optional[str] = None
    technicalMetadata: Optional[TechnicalMetadata] = None
    distribution: Optional[Distribution] = None


class NodeDatasetInfo(SQLModel, table=True):
    __tablename__ = "data_catalogue"
    #id: str = Field(default=None, primary_key=True)
    #id: Optional[int] = Field(default=None, primary_key=True)
    id: Optional[uuid_pkg.UUID] = Field(default_factory=uuid_pkg.uuid4,
                                             primary_key=True)
    node: str
    path: str
    use_case: str # to change into use_case
    dataset_role: Optional[str] = None
    dataset_meta: Optional[Dict[str, Any]] = Field(default=None, sa_column=Column(JSONType))

    dataset_role: Optional[str] = None
    collection_id: Optional[str] = None
    configuration_version: Optional[str] = None
    dataset_meta: Optional[dict] = Field(default=None, sa_column=Column(JSONType))
    evaluation_configuration: Optional[dict] = Field(default=None, sa_column=Column(JSONType))

    timestamp: datetime = Field(default_factory=datetime.utcnow,
                                sa_column=Column(DateTime(timezone=False), nullable=False))
    @field_serializer("timestamp")
    def serialize_ts(self, ts: datetime):
        return ts.isoformat()
        
    num_records: Optional[int] = None
    num_features: Optional[int] = None
    
    #data_schema: Optional[Dict[str, Any]] = Field(
    #    sa_column=Column(JSONType)#(JSONB)
    #)

    dataset_metadata: Optional[DatasetMetadata] = Field(
        sa_column=Column(JSONType)
    )

#class UseCase(SQLModel, table=True):
#    __tablename__ = "usecases"
#
#    use_case: str = Field(primary_key=True)
#    nodes: List[str] = Field(default_factory=list, sa_column=Column(ARRAY(String)))

#class UseCase(SQLModel, table=True):
#    __tablename__ = "usecases"
#    use_case: str = Field(primary_key=True)
#    datasets: list = Field(sa_column=Column(JSONB))

#class UseCase(SQLModel, table=True):
#    use_case: str = Field(primary_key=True)
#    datasets: list[dict] = Field(
#        default_factory=list,
#        sa_column=Column(JSON)
#    )

'''
class UseCase(SQLModel, table=True):
    __tablename__ = "usecases"

    use_case: str = Field(primary_key=True)

    # Python-side default is created by Pydantic (avoid mutable default pitfall)
    # sa_column instructs SQLAlchemy to create an ARRAY of JSONB on Postgres
    datasets: List[Dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column(ARRAY(JSONB), nullable=False)
    )
'''

class UseCase(SQLModel, table=True):
    __tablename__ = "usecases"

    use_case: str = Field(primary_key=True)

    #datasets: List[str] = Field(
    #    default_factory=list,
    #    sa_column=Column(ARRAY(String), nullable=False)
    #)

    # dictionary mapping node → list of URLs
    datasets: Dict[str, List[str]] = Field(
        default_factory=dict,
        sa_column=Column(JSONType, nullable=False)#Column(JSONB, nullable=False)
    )

    #nodes: list[str] = Field(
    #    default_factory=list,
    #    sa_column=Column(ARRAY(String), nullable=False)
    #)



class RemoveDatasetObject(BaseModel):
    node: str
    use_case: str # to change into use_case
    path: str

class TaskStatus(str, Enum):
    pending = "pending"
    running = "running"
    success = "success"
    cancelled = "cancelled"
    failed = "failed"
    
class FilterInput(BaseModel):
    column: str
    operator: str = "="
    filter_value: str

class SyntheticDatasetGenerationRequestStatus(BaseModel):
    username: str
    model: str
    n_sample: int
    disease: str
    filters: List[FilterInput] = Field(default_factory=list)


class UpdateSdgTaskBody(BaseModel):
    task_id: str
    status: Literal["pending", "running", "cancelled", "success", "failed"]
    synthetic_data_uri: Optional[str] = None

class SyntheticDatasetGenerationRequestStatusTable(
    SQLModel,
    SyntheticDatasetGenerationRequestStatus,
    table=True,
):
    __tablename__ = "request_center"
    task_id: Optional[uuid_pkg.UUID] = Field(default_factory=uuid_pkg.uuid4,
                                             primary_key=True)
    # Preserve the existing naive UTC column with SQLModel's datetime binder.
    created_at: Optional[datetime] = Field(
        default_factory=datetime.utcnow,
        sa_column=Column(DateTime(timezone=False)),
    )
    status: Optional[TaskStatus] = Field(default=TaskStatus.pending)
    queried_data_uri: Optional[str] = Field(default=None)

    filters: List[Dict[str, Any]] = Field(
        default_factory=list,
        sa_column=Column("filters", JSONType),
        repr=False,
    )
    
    @classmethod
    def convert_to_db_entry(cls, req: SyntheticDatasetGenerationRequestStatus) -> "SyntheticDatasetGenerationRequestStatusTable":
        """Construct the row for db from the API input model"""
        return cls(
            username=req.username,
            model=req.model,
            n_sample=req.n_sample,
            disease=req.disease,
            # Convertimos objetos FilterInput -> dicts JSON
            filters=[f.model_dump() for f in (req.filters or [])],

        )



class SyntheticDataPool(SQLModel, table=True):
    """Model for storing synthetic data pool records."""
    __tablename__ = "synthetic_data_pools"

    pool_id: str = Field(default_factory=lambda: str(uuid_pkg.uuid4()), primary_key=True)
    use_case: str = Field(index=True)
    sdg_model_name: str
    node_name: str
    status: str = Field(default="pending_approval")  # pending_approval, approved, rejected, published
    n_samples: int

    # Metadata (stored as JSON)
    s3_uris: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSONType))
    local_paths: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSONType))
    validation_reports: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSONType))
    validation_details: Dict[str, Any] = Field(default_factory=dict, sa_column=Column(JSONType))

    # Approval workflow
    approval_reason: Optional[str] = None
    rejection_reason: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None
    rejected_by: Optional[str] = None
    rejected_at: Optional[datetime] = None

    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow,
                                 sa_column=Column(DateTime(timezone=False), nullable=False))
    updated_at: datetime = Field(default_factory=datetime.utcnow,
                                 sa_column=Column(DateTime(timezone=False), nullable=False))

class NodeInfo(SQLModel, table=True):
    """Model for storing node capability/metadata."""
    __tablename__ = "node_info"

    node_name: str = Field(primary_key=True)
    cpu_cores: Optional[int] = None
    memory_gb: Optional[float] = None
    storage_gb: Optional[float] = None
    score: Optional[float] = None  # Composite score for node selection
    capacity: Optional[str] = None
    status: str = Field(default="active")  # active, inactive, degraded

    # Timestamps
    created_at: datetime = Field(default_factory=datetime.utcnow)
    updated_at: datetime = Field(default_factory=datetime.utcnow)


class EvaluationDocuments(SQLModel, table=True):
    __tablename__ = "evaluation_documents"
    version: str = Field(primary_key=True)
    use_case: str = Field(index=True)
    created_at: datetime = Field(default_factory=datetime.utcnow,
                                 sa_column=Column(DateTime(timezone=False), nullable=False))
    documents: dict = Field(sa_column=Column(JSONType))
    s3_uris: dict = Field(sa_column=Column(JSONType))
