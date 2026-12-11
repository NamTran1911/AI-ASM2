from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field


class OrderCreate(BaseModel):
    customer_name: str
    product_description: str
    priority: Optional[str] = None
    status: str = "Pending"


class OrderUpdate(BaseModel):
    customer_name: Optional[str] = None
    product_description: Optional[str] = None
    priority: Optional[str] = None
    status: Optional[str] = None


class PredictRequest(BaseModel):
    product_description: str


class BatchPredictRequest(BaseModel):
    descriptions: List[str] = Field(..., min_length=1, max_length=200)


class RecommendRequest(BaseModel):
    product_description: str
    customer_name: Optional[str] = "Quý khách"
    top_k: int = Field(default=5, ge=1, le=15)


class LoginRequest(BaseModel):
    identifier: str  # username or email
    password: str


class RegisterRequest(BaseModel):
    username: str = Field(..., min_length=3, max_length=40)
    email: str = Field(..., min_length=5, max_length=120)
    full_name: str = Field(..., min_length=2, max_length=80)
    password: str = Field(..., min_length=6, max_length=100)


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    email: str
    otp: str
    new_password: str = Field(..., min_length=6, max_length=100)


class UserOut(BaseModel):
    user_id: int
    username: str
    email: str
    full_name: str
    role: str


class OrderLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    log_id: int
    order_id: int
    action: str
    recipient: Optional[str] = None
    email_subject: Optional[str] = None
    email_content: str
    status: str
    created_at: datetime


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    order_id: int
    customer_name: str
    product_description: str
    priority: str
    status: str
    created_at: datetime
    updated_at: Optional[datetime] = None
