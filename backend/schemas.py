"""Pydantic 请求/响应模型"""
from typing import List, Optional

from pydantic import BaseModel


class LoginIn(BaseModel):
    username: str
    password: str

class UserOut(BaseModel):
    id: int
    username: str
    displayName: str
    role: str
    mustChangePassword: bool = False


class LoginOut(BaseModel):
    ok: bool
    token: str
    user: UserOut


class SetCountIn(BaseModel):
    cabinetId: int
    shelf: int
    count: int


class RenameIn(BaseModel):
    cabinetId: int
    shelf: int
    slot: int
    name: str
    code: Optional[str] = None
    # 档案日期：'' = 未填写，'永久' = 永久保存，其余为年份（如 '2026'）
    archiveDate: Optional[str] = None


class UploadIn(BaseModel):
    cabinetId: int
    shelf: int
    slot: int
    filename: str
    mime: str
    dataBase64: str
    # 上传文件夹时带上的相对路径（含文件名，如 "通知/附件1/方案.doc"）；单文件上传可省略
    relativePath: Optional[str] = ''


class RestoreIn(BaseModel):
    dataBase64: str
    filename: Optional[str] = ''


class ImportRowIn(BaseModel):
    cabinet: int
    layer: int
    slot: int
    name: str
    code: str = ''
    # None（CSV 没有这一列）= 保留原有档案日期；'' = 显式清空
    archiveDate: Optional[str] = None


class ImportIn(BaseModel):
    rows: List[ImportRowIn]


class UpdateCatalogIn(BaseModel):
    cabinetId: int
    shelves: List[List[str]]
    codes: Optional[List[List[str]]] = None
    # 与 codes 同形状的档案日期二维数组
    dates: Optional[List[List[str]]] = None


class LabelConfigIn(BaseModel):
    """档案盒标签样式（全局）：字段全部可选，缺省表示不改动。
    顶部单位 logo 是固定资源，不可配置。"""
    codeLabel: Optional[str] = None
    dateLabel: Optional[str] = None
    permanentText: Optional[str] = None
    department: Optional[str] = None
    team: Optional[str] = None


class ConfigCabinetIn(BaseModel):
    doorType: str
    name: Optional[str] = ''
    shelfColors: Optional[List[str]] = None


class ConfigIn(BaseModel):
    cabinets: List[ConfigCabinetIn]


class UserCreateIn(BaseModel):
    username: str
    displayName: Optional[str] = ''
    password: Optional[str] = None
    role: Optional[str] = 'viewer'


class UserUpdateIn(BaseModel):
    displayName: Optional[str] = None
    password: Optional[str] = None
    role: Optional[str] = None


class ChangePasswordIn(BaseModel):
    oldPassword: str
    newPassword: str


class CabinetOut(BaseModel):
    id: int
    name: str
    doorType: str
    shelfColors: Optional[List[str]] = None
    shelves: List[List[str]]
    codes: List[List[str]] = []
    dates: List[List[str]] = []


class CatalogOut(BaseModel):
    ok: bool
    cabinets: List[CabinetOut]
    labelConfig: Optional[LabelConfigIn] = None


class FileOut(BaseModel):
    id: int
    cabinetId: int
    shelf: int
    slot: int
    originalName: str
    mime: str
    size: int
    createdAt: str
    url: str
    previewUrl: str
    downloadable: bool


class AuditOut(BaseModel):
    id: int
    time: str
    username: str
    action: str
    detail: str
    ip: str
