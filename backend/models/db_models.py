from sqlalchemy import Column, String, DateTime, ForeignKey, Text, Uuid, text
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from database import Base

class User(Base):
    __tablename__ = "users"

    id = Column(Uuid(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    username = Column(String, nullable=False)
    email = Column(String, nullable=False)
    password_hash = Column(String, nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    datasets = relationship("Dataset", back_populates="owner")
    dashboards = relationship("Dashboard", back_populates="user")

class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(Uuid(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id = Column(Uuid(as_uuid=False), ForeignKey("users.id"), nullable=True)
    name = Column(String, nullable=False)
    file_path = Column(String, nullable=False)
    schema_json = Column(String, nullable=True)  # Updated to match SQL
    transformations = Column(Text, nullable=True)  # JSON list of steps
    measures = Column(Text, nullable=True)        # JSON list of measure definitions
    uploaded_at = Column(DateTime, server_default=func.now())

    owner = relationship("User", back_populates="datasets")
    dashboards = relationship("Dashboard", back_populates="dataset", cascade="all, delete-orphan")

class Dashboard(Base):
    __tablename__ = "dashboards"

    id = Column(Uuid(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    user_id = Column(Uuid(as_uuid=False), ForeignKey("users.id"), nullable=True)
    dataset_id = Column(Uuid(as_uuid=False), ForeignKey("datasets.id"), nullable=False)
    name = Column(String, nullable=False)
    filters = Column(String, nullable=True) # JSON
    charts = Column(String, nullable=True)  # JSON
    layout = Column(String, nullable=True)  # JSON
    created_at = Column(DateTime, server_default=func.now())

    user = relationship("User", back_populates="dashboards")
    dataset = relationship("Dataset", back_populates="dashboards")
    shares = relationship("DashboardShare", back_populates="dashboard", cascade="all, delete-orphan")
    reports = relationship("Report", back_populates="dashboard", cascade="all, delete-orphan")

class Report(Base):
    __tablename__ = "reports"

    id = Column(Uuid(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    dashboard_id = Column(Uuid(as_uuid=False), ForeignKey("dashboards.id"), nullable=False)
    report_type = Column(String, nullable=False)  # pdf, png, etc.
    file_path = Column(String, nullable=False)
    created_at = Column(DateTime, server_default=func.now())

    dashboard = relationship("Dashboard", back_populates="reports")

class DashboardShare(Base):
    __tablename__ = "dashboard_shares"

    id = Column(Uuid(as_uuid=False), primary_key=True, server_default=text("gen_random_uuid()"))
    dashboard_id = Column(Uuid(as_uuid=False), ForeignKey("dashboards.id"), nullable=False)
    shared_with_user_id = Column(Uuid(as_uuid=False), ForeignKey("users.id"), nullable=False)
    permission = Column(String, default="view")  # view, edit
    shared_at = Column(DateTime, server_default=func.now())

    dashboard = relationship("Dashboard", back_populates="shares")
    shared_user = relationship("User")
