# backend/models/service.py
import datetime
from typing import List, Optional, Any, Dict
from pydantic import BaseModel, Field, constr, field_validator, model_validator, ConfigDict

# --- LLM Binding Models ---
class LLMBindingBase(BaseModel):
    alias: constr(min_length=1, max_length=100)
    name: constr(min_length=1, max_length=100)
    config: Dict[str, Any] = Field(default_factory=dict)
    default_model_name: Optional[str] = None
    is_active: bool = True

class LLMBindingCreate(LLMBindingBase):
    pass

class LLMBindingUpdate(BaseModel):
    alias: Optional[constr(min_length=1, max_length=100)] = None
    name: Optional[constr(min_length=1, max_length=100)] = None
    config: Optional[Dict[str, Any]] = None
    default_model_name: Optional[str] = None
    is_active: Optional[bool] = None

class LLMBindingPublicAdmin(LLMBindingBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None
    model_aliases: Optional[Dict[str, Any]] = None

# --- TTI Binding Models ---
class TTIBindingBase(BaseModel):
    alias: constr(min_length=1, max_length=100)
    name: constr(min_length=1, max_length=100)
    config: Dict[str, Any] = Field(default_factory=dict)
    default_model_name: Optional[str] = None
    is_active: bool = True

class TTIBindingCreate(TTIBindingBase):
    pass

class TTIBindingUpdate(BaseModel):
    alias: Optional[constr(min_length=1, max_length=100)] = None
    name: Optional[constr(min_length=1, max_length=100)] = None
    config: Optional[Dict[str, Any]] = None
    default_model_name: Optional[str] = None
    is_active: Optional[bool] = None

class TTIBindingPublicAdmin(TTIBindingBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None
    model_aliases: Optional[Dict[str, Any]] = None

# --- TTS Binding Models ---
class TTSBindingBase(BaseModel):
    alias: constr(min_length=1, max_length=100)
    name: constr(min_length=1, max_length=100)
    config: Dict[str, Any] = Field(default_factory=dict)
    default_model_name: Optional[str] = None
    is_active: bool = True

class TTSBindingCreate(TTSBindingBase):
    pass

class TTSBindingUpdate(BaseModel):
    alias: Optional[constr(min_length=1, max_length=100)] = None
    name: Optional[constr(min_length=1, max_length=100)] = None
    config: Optional[Dict[str, Any]] = None
    default_model_name: Optional[str] = None
    is_active: Optional[bool] = None

class TTSBindingPublicAdmin(TTSBindingBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None
    model_aliases: Optional[Dict[str, Any]] = None

# --- STT Binding Models ---
class STTBindingBase(BaseModel):
    alias: constr(min_length=1, max_length=100)
    name: constr(min_length=1, max_length=100)
    config: Dict[str, Any] = Field(default_factory=dict)
    default_model_name: Optional[str] = None
    is_active: bool = True

class STTBindingCreate(STTBindingBase):
    pass

class STTBindingUpdate(BaseModel):
    alias: Optional[constr(min_length=1, max_length=100)] = None
    name: Optional[constr(min_length=1, max_length=100)] = None
    config: Optional[Dict[str, Any]] = None
    default_model_name: Optional[str] = None
    is_active: Optional[bool] = None

class STTBindingPublicAdmin(STTBindingBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None
    model_aliases: Optional[Dict[str, Any]] = None

# --- TTV Binding Models (New) ---
class TTVBindingBase(BaseModel):
    alias: constr(min_length=1, max_length=100)
    name: constr(min_length=1, max_length=100)
    config: Dict[str, Any] = Field(default_factory=dict)
    default_model_name: Optional[str] = None
    is_active: bool = True

class TTVBindingCreate(TTVBindingBase):
    pass

class TTVBindingUpdate(BaseModel):
    alias: Optional[constr(min_length=1, max_length=100)] = None
    name: Optional[constr(min_length=1, max_length=100)] = None
    config: Optional[Dict[str, Any]] = None
    default_model_name: Optional[str] = None
    is_active: Optional[bool] = None

class TTVBindingPublicAdmin(TTVBindingBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None
    model_aliases: Optional[Dict[str, Any]] = None

# --- TTM Binding Models (New) ---
class TTMBindingBase(BaseModel):
    alias: constr(min_length=1, max_length=100)
    name: constr(min_length=1, max_length=100)
    config: Dict[str, Any] = Field(default_factory=dict)
    default_model_name: Optional[str] = None
    is_active: bool = True

class TTMBindingCreate(TTMBindingBase):
    pass

class TTMBindingUpdate(BaseModel):
    alias: Optional[constr(min_length=1, max_length=100)] = None
    name: Optional[constr(min_length=1, max_length=100)] = None
    config: Optional[Dict[str, Any]] = None
    default_model_name: Optional[str] = None
    is_active: Optional[bool] = None

class TTMBindingPublicAdmin(TTMBindingBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    created_at: Optional[datetime.datetime] = None
    updated_at: Optional[datetime.datetime] = None
    model_aliases: Optional[Dict[str, Any]] = None

# --- Model Alias Models ---
class ModelAlias(BaseModel):
    icon: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    has_vision: bool = True
    ctx_size: Optional[int] = Field(None, ge=1)
    ctx_size_locked: bool = False
    temperature: Optional[float] = Field(None, ge=0.0, le=2.0)
    top_k: Optional[int] = Field(None, ge=1)
    top_p: Optional[float] = Field(None, ge=0.0, le=1.0)
    repeat_penalty: Optional[float] = Field(None, ge=0.0)
    repeat_last_n: Optional[int] = Field(None, ge=0)
    allow_parameters_override: bool = True
    reasoning_activation: Optional[bool] = False
    reasoning_effort: Optional[str] = None
    reasoning_summary: Optional[bool] = False

class ModelAliasUpdate(BaseModel):
    original_model_name: str
    alias: ModelAlias
    new_model_name: Optional[str] = None
    # Optional: id of another binding the profile should be (re-)pointed to.
    # When set, the profile is removed from the URL binding and written into
    # that binding's model_aliases (keeping title/description/icon/metadata).


class TtiModelAliasUpdate(BaseModel):
    original_model_name: str
    alias: Dict[str, Any]
    new_model_name: Optional[str] = None

class TtsModelAliasUpdate(BaseModel):
    original_model_name: str
    alias: Dict[str, Any]
    new_model_name: Optional[str] = None

class SttModelAliasUpdate(BaseModel):
    original_model_name: str
    alias: Dict[str, Any]
    new_model_name: Optional[str] = None

class TtvModelAliasUpdate(BaseModel):
    original_model_name: str
    alias: Dict[str, Any]
    new_model_name: Optional[str] = None

class TtmModelAliasUpdate(BaseModel):
    original_model_name: str
    alias: Dict[str, Any]
    new_model_name: Optional[str] = None

class ModelAliasDelete(BaseModel):
    original_model_name: str

class BindingModel(BaseModel):
    original_model_name: str
    alias: Optional[Dict[str, Any]] = None

class ModelNamePayload(BaseModel):
    model_name: str

# --- Zoo Models ---
class MCPBase(BaseModel):
    name: constr(min_length=1, max_length=100)
    client_id: Optional[str] = None
    url: str
    icon: Optional[str] = None
    active: Optional[bool] = True
    type: Optional[str] = "user"
    authentication_type: Optional[str] = "none"
    authentication_key: Optional[str] = ""
    secret_ref: Optional[str] = None
    secret_profile: Optional[str] = None
    secret_header_name: Optional[str] = None
    sso_redirect_uri: Optional[str] = None
    sso_user_infos_to_share: List[str] = Field(default_factory=list)

    @field_validator('sso_user_infos_to_share', mode='before')
    @classmethod
    def validate_sso_user_infos(cls, v: Any) -> List[str]:
        if v is None: return []
        return v
        
class MCPCreate(MCPBase):
    pass

class MCPUpdate(BaseModel):
    name: Optional[constr(min_length=1, max_length=100)] = None
    url: Optional[str] = None
    icon: Optional[str] = None
    active: Optional[bool] = True
    type: Optional[str] = "user"
    authentication_type: Optional[str] = "none"
    authentication_key: Optional[str] = ""
    secret_ref: Optional[str] = None
    secret_profile: Optional[str] = None
    secret_header_name: Optional[str] = None
    sso_redirect_uri: Optional[str] = None
    sso_user_infos_to_share: Optional[List[str]] = None
class MCPPublic(MCPBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    owner_username: Optional[str|None] = None
    created_at: datetime.datetime
    updated_at: datetime.datetime

class AppZooRepositoryCreate(BaseModel):
    name: constr(min_length=1, max_length=100)
    url: Optional[str] = None
    path: Optional[str] = None

    @model_validator(mode='before')
    def check_url_or_path_exclusive(cls, values: Dict[str, Any]) -> Dict[str, Any]:
        url, path = values.get('url'), values.get('path')
        if not (url or path) or (url and path):
            raise ValueError('Either url or path must be provided, but not both.')
        return values

class AppZooRepositoryPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    url: str
    type: str
    last_pulled_at: Optional[datetime.datetime] = None
    created_at: datetime.datetime
    is_deletable: bool = True

class MCPZooRepositoryCreate(BaseModel):
    name: constr(min_length=1, max_length=100)
    url: Optional[str] = None
    path: Optional[str] = None

    @model_validator(mode='before')
    def check_url_or_path_exclusive(cls, values: Dict[str, Any]) -> Dict[str, Any]:
        url, path = values.get('url'), values.get('path')
        if not (url or path) or (url and path):
            raise ValueError('Either url or path must be provided, but not both.')
        return values

class MCPZooRepositoryPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    url: str
    type: str
    last_pulled_at: Optional[datetime.datetime] = None
    created_at: datetime.datetime
    is_deletable: bool = True

class PromptZooRepositoryCreate(BaseModel):
    name: constr(min_length=1, max_length=100)
    url: Optional[str] = None
    path: Optional[str] = None

    @model_validator(mode='before')
    def check_url_or_path_exclusive(cls, values: Dict[str, Any]) -> Dict[str, Any]:
        url, path = values.get('url'), values.get('path')
        if not (url or path) or (url and path):
            raise ValueError('Either url or path must be provided, but not both.')
        return values

class PromptZooRepositoryPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    url: str
    type: str
    last_pulled_at: Optional[datetime.datetime] = None
    created_at: datetime.datetime
    is_deletable: bool = True

class PersonalityZooRepositoryCreate(BaseModel):
    name: constr(min_length=1, max_length=100)
    url: Optional[str] = None
    path: Optional[str] = None

    @model_validator(mode='before')
    def check_url_or_path_exclusive(cls, values: Dict[str, Any]) -> Dict[str, Any]:
        url, path = values.get('url'), values.get('path')
        if not (url or path) or (url and path):
            raise ValueError('Either url or path must be provided, but not both.')
        return values

class PersonalityZooRepositoryPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    url: str
    type: str
    last_pulled_at: Optional[datetime.datetime] = None
    created_at: datetime.datetime
    is_deletable: bool = True
        
class ZooAppInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    id: Optional[str] = None
    name: str
    repository: str
    folder_name: str
    icon: Optional[str] = None
    is_installed: bool = False
    is_broken: bool = False
    is_legacy_scripted: bool = False
    has_readme: bool = False
    author: Optional[str] = None
    category: Optional[str] = None
    creation_date: Optional[str] = None
    description: Optional[str] = None
    disclaimer: Optional[str] = None
    last_update_date: Optional[str] = None
    model: Optional[str] = None
    version: Optional[str] = None
    features: Optional[Any] = None
    tags: Optional[List[str]] = None
    license: Optional[str] = None
    documentation: Optional[str] = None
    update_available: bool = False
    status: Optional[str] = None
    port: Optional[int] = None
    url: Optional[str] = None
    autostart: bool = False
    has_config_schema: bool = False
    has_dot_env_config: bool = False
    # App Studio project id backing an installed app (admin-only fields; the
    # zoo endpoints require an admin). Lets the card open the app in Studio.
    studio_project_id: Optional[str] = None
    
    @field_validator('version', 'creation_date', 'last_update_date', mode='before')
    def coerce_to_string(cls, v):
        if v is not None:
            return str(v)
        return v

class ZooAppInfoResponse(BaseModel):
    items: List[ZooAppInfo]
    total: int
    page: int
    pages: int

class ZooMCPInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    id: Optional[str] = None
    name: str
    repository: str
    folder_name: str
    icon: Optional[str] = None
    is_installed: bool = False
    is_broken: bool = False
    has_readme: bool = False
    author: Optional[str] = None
    category: Optional[str] = None
    creation_date: Optional[str] = None
    description: Optional[str] = None
    disclaimer: Optional[str] = None
    last_update_date: Optional[str] = None
    model: Optional[str] = None
    version: Optional[str] = None
    features: Optional[Any] = None
    tags: Optional[List[str]] = None
    license: Optional[str] = None
    documentation: Optional[str] = None
    update_available: bool = False
    status: Optional[str] = None
    port: Optional[int] = None
    url: Optional[str] = None
    autostart: bool = False
    has_config_schema: bool = False
    has_dot_env_config: bool = False

    @field_validator('version', 'creation_date', 'last_update_date', mode='before')
    def coerce_to_string(cls, v):
        if v is not None:
            return str(v)
        return v

class ZooMCPInfoResponse(BaseModel):
    items: List[ZooMCPInfo]
    total: int
    page: int
    pages: int

class ZooPromptInfo(BaseModel):
    model_config = ConfigDict(populate_by_name=True)
    id: Optional[str] = None
    name: str
    repository: str
    folder_name: str
    icon: Optional[str] = None
    is_installed: bool = False
    has_readme: bool = False
    author: Optional[str] = None
    category: Optional[str] = None
    creation_date: Optional[str] = None
    description: Optional[str] = None
    disclaimer: Optional[str] = None
    last_update_date: Optional[str] = None
    version: Optional[str] = None
    tags: Optional[List[str]] = None
    update_available: bool = False
    content: Optional[str] = None
    repo_version: Optional[str] = None
    
    @field_validator('version', 'creation_date', 'last_update_date', mode='before')
    def coerce_to_string(cls, v):
        if v is not None:
            return str(v)
        return v

class ZooPromptInfoResponse(BaseModel):
    items: List[ZooPromptInfo]
    total: int
    page: int
    pages: int

class AppInstallRequest(BaseModel):
    repository: str
    folder_name: str
    # Apps are served by the platform under their studio sub-path: no port is
    # allocated for them. The field stays optional so the admin UI can install
    # an app without one; MCP servers still require a valid port.
    port: Optional[int] = Field(None, gt=1024, lt=65536)
    autostart: bool = False

class PromptInstallRequest(BaseModel):
    repository: str
    folder_name: str

class AppActionResponse(BaseModel):
    success: bool
    message: str

class AppBase(BaseModel):
    name: constr(min_length=1, max_length=100)
    client_id: Optional[str] = None
    url: Optional[str] = None
    icon: Optional[str] = None
    active: Optional[bool] = True
    type: Optional[str] = "user"
    authentication_type: Optional[str] = "none"
    authentication_key: Optional[str] = ""
    sso_redirect_uri: Optional[str] = None
    sso_user_infos_to_share: List[str] = Field(default_factory=list)
    description: Optional[str] = None
    author: Optional[str] = None
    version: Optional[str] = None
    category: Optional[str] = None
    tags: List[str] = Field(default_factory=list)
    is_installed: bool = False
    autostart: bool = False
    port: Optional[int] = None
    allow_openai_api_access: bool = False

    @field_validator('sso_user_infos_to_share', 'tags', mode='before')
    @classmethod
    def validate_to_list(cls, v: Any) -> List[str]:
        if v is None:
            return []
        return v

class AppCreate(AppBase):
    @model_validator(mode='after')
    def check_url_or_installed(self) -> 'AppCreate':
        if not self.is_installed and not self.url:
            raise ValueError('URL is required for non-installed apps')
        return self

class AppUpdate(BaseModel):
    name: Optional[constr(min_length=1, max_length=100)] = None
    url: Optional[str] = None
    icon: Optional[str] = None
    active: Optional[bool] = None
    type: Optional[str] = None
    authentication_type: Optional[str] = None
    authentication_key: Optional[str] = None
    sso_redirect_uri: Optional[str] = None
    sso_user_infos_to_share: Optional[List[str]] = None
    description: Optional[str] = None
    author: Optional[str] = None
    version: Optional[str] = None
    category: Optional[str] = None
    tags: Optional[List[str]] = None
    autostart: Optional[bool] = None
    port: Optional[int] = None
    allow_openai_api_access: Optional[bool] = None

class AppPublic(AppBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    owner_username: Optional[str] = None
    created_at: datetime.datetime
    updated_at: datetime.datetime
    status: Optional[str] = None
    pid: Optional[int] = None
    autostart: bool = False
    update_available: bool = False
    repo_version: Optional[str] = None
    has_config_schema: bool = False
    has_dot_env_config: bool = False
    item_type: Optional[str] = 'app'
    # App Studio project id backing an installed/published app (used by the
    # admin screens to jump straight into the Studio workspace).
    studio_project_id: Optional[str] = None

class ToolInfo(BaseModel):
    name: str
    description: Optional[str] = None
    is_active: bool = False

class AppLog(BaseModel):
    log_content: str
