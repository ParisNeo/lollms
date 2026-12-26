# backend/models/user.py
from typing import Optional, List, Dict, Any
from pydantic import BaseModel, Field, EmailStr, ConfigDict
from datetime import datetime, date

class UserMCPAccessInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    name: str
    display_name: Optional[str] = None
    description: Optional[str] = None
    icon: Optional[str] = None
    is_personal: bool


class UserCreatePublic(BaseModel):
    username: str
    password: str
    email: Optional[EmailStr] = None

class UserCreateAdmin(BaseModel):
    # Tolerate extra fields the admin create-user modal sends (herd config,
    # studio params, future additions) so a frontend↔backend drift can never
    # surface as an opaque ``422 Unprocessable Content``.
    model_config = ConfigDict(extra="ignore")

    username: str
    password: str
    email: Optional[EmailStr] = None
    is_admin: bool = False
    is_moderator: bool = False
    lollms_model_name: Optional[str] = None
    llm_temperature: Optional[float] = None
    llm_top_k: Optional[int] = None
    llm_top_p: Optional[float] = None
    llm_repeat_penalty: Optional[float] = None
    llm_repeat_last_n: Optional[int] = None
    put_thoughts_in_context: bool = False
    tti_binding_model_name: Optional[str] = None
    tts_binding_model_name: Optional[str] = None
    stt_binding_model_name: Optional[str] = None
    ttv_binding_model_name: Optional[str] = None
    safe_store_vectorizer: Optional[str] = None
    rag_top_k: Optional[int] = None
    max_rag_len: Optional[int] = None
    rag_n_hops: Optional[int] = None
    rag_min_sim_percent: Optional[float] = None
    rag_use_graph: Optional[bool] = None
    rag_graph_response_type: Optional[str] = None
    rag_retrieval_mode: Optional[str] = "hybrid"
    rag_dense_weight: Optional[float] = 0.5
    rag_bm25_weight: Optional[float] = 0.5
    rag_graph_weight: Optional[float] = 0.3
    rag_rrf_k: Optional[int] = 60
    first_page: str = "feed"
    message_font_size: int = 14
    auto_title: bool = False
    chat_active: bool = True
    fun_mode: bool = False
    show_token_counter: bool = True
    receive_notification_emails: bool = True
    is_searchable: bool = True
    image_generation_enabled: bool = False
    image_generation_system_prompt: Optional[str] = None
    image_annotation_enabled: bool = False
    image_editing_enabled: bool = False
    inline_widgets_enabled: bool = True
    office_tools_enabled: bool = False
    powerpoint_enabled: bool = False
    word_enabled: bool = False
    excel_enabled: bool = False
    enable_pptx_builder: bool = False
    enable_pdf: bool = False
    enable_powerbi: bool = False
    enable_outlook: bool = False
    enable_toolset_editing: bool = False
    enable_skill_editing: bool = False
    enable_toolsmith: bool = False
    enable_skillmaker: bool = False
    enable_code_execution: bool = False
    allow_dynamic_tools: bool = False
    compact_workspace_tree: bool = False
    enable_generate_video: bool = False
    enable_edit_video: bool = False
    enable_generate_music: bool = False
    enable_edit_music: bool = False
    enable_synthesize_speech: bool = False
    enable_stt: bool = False
    suppress_images: bool = False
    enable_vlm_query: bool = False
    enable_computer_use: bool = False
    # --- Vision ---
    dynamic_effort: bool = False
    list_available_models: bool = False
    prehydrate_rag: bool = True
    enable_data_tools: bool = True
    enable_episodic_memory: bool = False
    enable_deep_memory_pulling: bool = False
    enable_books: bool = False
    auto_activate_artefacts: bool = True
    forward_artefact_chunks: bool = True
    enable_in_message_status: bool = True
    clean_reasoning_at_save: bool = True
    verbose: bool = False
    debug: bool = False
    debug_export: bool = False
    activate_generated_images: bool = False
    max_image_width: Optional[int] = -1
    max_image_height: Optional[int] = -1
    compress_images: bool = False
    image_compression_quality: int = 85
    memory_enabled: bool = False
    auto_memory_enabled: bool = False
    skills_library_enabled: bool = False
    skills_building_enabled: bool = False
    form_building_enabled: bool = True
    herd_mode_enabled: bool = False
    herd_rounds: int = 2
    artefacts_enabled: bool = True
    reasoning_activation: bool = False
    reasoning_effort: Optional[str] = None
    reasoning_summary: bool = False
    web_search_enabled: bool = False
    web_search_providers: List[str] = Field(default_factory=lambda: ["google"])
    web_search_deep_analysis: bool = False
    street_view_enabled: bool = False
    google_drive_enabled: bool = False
    google_calendar_enabled: bool = False
    google_gmail_enabled: bool = False
    google_client_secret_json: Optional[str] = None
    scheduler_enabled: bool = False

class UserPasswordResetAdmin(BaseModel):
    user_id: int
    new_password: str

class AdminUserUpdate(BaseModel):
    """Payload for the admin single-user editor.

    The base model only declares the role/status fields, but the admin editor
    also tweaks model pointers, the landing page and any capability flag. We
    therefore declare the non-boolean core fields explicitly (for validation and
    OpenAPI docs) and allow extra keys so capability flags flow through to the
    endpoint's guarded ``setattr`` loop without a 422.
    """
    model_config = ConfigDict(extra="allow")

    is_admin: Optional[bool] = None
    is_moderator: Optional[bool] = None
    status: Optional[str] = None
    is_active: Optional[bool] = None

    # Model pointers / core assignments.
    lollms_model_name: Optional[str] = None
    tti_binding_model_name: Optional[str] = None
    tts_binding_model_name: Optional[str] = None
    stt_binding_model_name: Optional[str] = None
    ttv_binding_model_name: Optional[str] = None
    safe_store_vectorizer: Optional[str] = None
    llm_ctx_size: Optional[int] = None

    # Landing behaviour.
    first_page: Optional[str] = None
    last_discussion_id: Optional[str] = None

class BatchUsersSettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="allow")
    user_ids: List[int]
    settings: Optional[Dict[str, Any]] = None

class EmailUsersRequest(BaseModel):
    subject: str
    body: str
    user_ids: List[int] = Field(default_factory=list)
    send_to_all: bool = False
    background_color: Optional[str] = None
    send_as_text: bool = False

class EnhanceEmailRequest(BaseModel):
    subject: str
    body: str
    background_color: Optional[str] = None
    prompt: Optional[str] = None

class EnhancedEmailResponse(BaseModel):
    subject: str
    body: str
    background_color: Optional[str] = None

class UserPasswordChange(BaseModel):
    current_password: str
    new_password: str

class ForgotPasswordRequest(BaseModel):
    username_or_email: str

class PasswordResetRequest(BaseModel):
    token: str
    new_password: str

class DataZoneUpdate(BaseModel):
    data_zone: str

class MemoryUpdate(BaseModel):
    title: str
    content: str

class UserLLMParams(BaseModel):
    llm_temperature: Optional[float] = None
    llm_top_k: Optional[int] = None
    llm_top_p: Optional[float] = None
    llm_repeat_penalty: Optional[float] = None
    llm_repeat_last_n: Optional[int] = None
    put_thoughts_in_context: Optional[bool] = None
    reasoning_activation: Optional[bool] = None
    reasoning_effort: Optional[str] = None
    reasoning_summary: Optional[bool] = None

class AuthorPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    icon: Optional[str] = None
    is_admin: bool = False
    is_moderator: bool = False
    status: str = "active"

class UserPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    icon: Optional[str] = None
    is_admin: bool = False
    is_moderator: bool = False
    is_active: bool = True
    status: str = "active"
    created_at: Optional[datetime] = None

class UserRelationship(BaseModel):
    is_following: bool
    friendship_status: Optional[str] = None

class UserProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    user: UserPublic
    relationship: UserRelationship

class UserAuthDetails(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    username: str
    is_admin: bool
    is_moderator: bool = False
    is_active: bool
    status: str = "active"
    icon: Optional[str] = None
    first_name: Optional[str] = None
    family_name: Optional[str] = None
    email: Optional[str] = None
    birth_date: Optional[date] = None
    receive_notification_emails: bool = True
    is_searchable: bool = True
    first_login_done: bool = False
    data_zone: Optional[str] = None
    user_personal_info: Optional[str] = None
    share_personal_info_with_llm: bool = False
    lollms_model_name: Optional[str] = None
    tti_binding_model_name: Optional[str] = None
    iti_binding_model_name: Optional[str] = None
    tti_models_config: Optional[Dict[str, Any]] = None
    tts_binding_model_name: Optional[str] = None
    tts_models_config: Optional[Dict[str, Any]] = None
    stt_binding_model_name: Optional[str] = None
    stt_models_config: Optional[Dict[str, Any]] = None
    ttv_binding_model_name: Optional[str] = None
    ttv_models_config: Optional[Dict[str, Any]] = None
    safe_store_vectorizer: Optional[str] = None
    active_personality_id: Optional[str] = None
    active_voice_id: Optional[str] = None
    last_discussion_id: Optional[str] = None
    lollms_client_ai_name: Optional[str] = None
    llm_temperature: Optional[float] = None
    put_thoughts_in_context: bool = False
    rag_top_k: Optional[int] = 10
    max_rag_len: Optional[int] = 80000
    rag_n_hops: Optional[int] = 0
    rag_min_sim_percent: Optional[float] = 50.0
    rag_use_graph: bool = False
    rag_graph_response_type: Optional[str] = 'chunks_summary'
    rag_retrieval_mode: Optional[str] = 'hybrid'
    rag_dense_weight: Optional[float] = 0.5
    rag_bm25_weight: Optional[float] = 0.5
    rag_graph_weight: Optional[float] = 0.3
    rag_rrf_k: Optional[int] = 60
    default_rag_chunk_size: Optional[int] = 1024
    default_rag_chunk_overlap: Optional[int] = 256
    default_rag_metadata_mode: Optional[str] = "none"
    auto_title: bool = False
    chat_active: bool = True
    first_page: str = "feed"
    ai_response_language: Optional[str] = "auto"
    force_ai_response_language: bool = False
    fun_mode: bool = False
    show_token_counter: bool = True
    discussion_sorting_mode: str = "date"
    discussion_sorting_order: str = "desc"
    openai_api_service_enabled: bool = False
    openai_api_require_key: bool = True
    ollama_service_enabled: bool = False
    ollama_require_key: bool = True
    include_memory_date_in_context: bool = False
    llm_settings_overridden: bool = False
    rag_settings_forced: bool = False
    tti_model_forced: bool = False
    iti_model_forced: bool = False
    latex_builder_enabled: bool = False
    allow_user_chunking_config: bool = True
    default_chunk_size: int = 2048
    default_chunk_overlap: int = 256
    coding_style_constraints: Optional[str] = None
    programming_language_preferences: Optional[str] = None
    tell_llm_os: bool = False
    share_dynamic_info_with_llm: bool = True
    message_font_size: int = 14
    image_studio_prompt: Optional[str] = None
    image_studio_negative_prompt: Optional[str] = None
    image_studio_image_size: Optional[str] = "1024x1024"
    image_studio_n_images: int = 1
    image_studio_seed: int = -1
    image_studio_generation_params: Optional[Dict[str, Any]] = None
    image_generation_enabled: bool = False
    image_generation_system_prompt: Optional[str] = None
    image_annotation_enabled: bool = False
    image_editing_enabled: bool = False
    inline_widgets_enabled: bool = True
    office_tools_enabled: bool = False
    powerpoint_enabled: bool = False
    word_enabled: bool = False
    excel_enabled: bool = False
    enable_pptx_builder: bool = False
    enable_pdf: bool = False
    enable_powerbi: bool = False
    enable_outlook: bool = False
    enable_toolset_editing: bool = False
    enable_skill_editing: bool = False
    enable_toolsmith: bool = False
    enable_skillmaker: bool = False
    enable_code_execution: bool = False
    allow_dynamic_tools: bool = False
    compact_workspace_tree: bool = False
    enable_generate_video: bool = False
    enable_edit_video: bool = False
    enable_generate_music: bool = False
    enable_edit_music: bool = False
    enable_synthesize_speech: bool = False
    enable_stt: bool = False
    suppress_images: bool = False
    enable_vlm_query: bool = False
    enable_computer_use: bool = False
    orchestrator_mode: bool = False
    dynamic_effort: bool = False
    list_available_models: bool = False
    prehydrate_rag: bool = True
    enable_data_tools: bool = True
    enable_episodic_memory: bool = False
    enable_deep_memory_pulling: bool = False
    enable_books: bool = False
    auto_activate_artefacts: bool = True
    forward_artefact_chunks: bool = True
    enable_in_message_status: bool = True
    clean_reasoning_at_save: bool = True
    verbose: bool = False
    debug: bool = False
    debug_export: bool = False
    note_generation_enabled: bool = False
    activate_generated_images: bool = False
    memory_enabled: bool = False
    auto_memory_enabled: bool = False
    skills_library_enabled: bool = False
    skills_building_enabled: bool = False
    form_building_enabled: bool = True
    artefacts_enabled: bool = True
    herd_mode_enabled: bool = False
    herd_participants: List[Dict[str, str]] = Field(default_factory=list)
    herd_precode_participants: List[Dict[str, str]] = Field(default_factory=list)
    herd_postcode_participants: List[Dict[str, str]] = Field(default_factory=list)
    herd_rounds: int = 2
    herd_dynamic_mode: bool = False
    herd_model_pool: List[Dict[str, str]] = Field(default_factory=list)
    preferred_name: Optional[str] = None
    reasoning_activation: bool = False
    reasoning_effort: Optional[str] = None
    reasoning_summary: bool = False
    max_image_width: Optional[int] = -1
    max_image_height: Optional[int] = -1
    compress_images: bool = False
    image_compression_quality: int = 85
    google_api_key: Optional[str] = None
    google_cse_id: Optional[str] = None
    web_search_enabled: bool = False
    web_search_providers: List[str] = Field(default_factory=lambda: ["google"])
    web_search_deep_analysis: bool = False
    street_view_enabled: bool = False
    google_drive_enabled: bool = False
    google_calendar_enabled: bool = False
    google_gmail_enabled: bool = False
    google_client_secret_json: Optional[str] = None
    scheduler_enabled: bool = False

class UserUpdate(BaseModel):
    first_name: Optional[str] = None
    family_name: Optional[str] = None
    email: Optional[EmailStr] = None
    birth_date: Optional[date] = None
    icon: Optional[str] = None
    preferred_name: Optional[str] = None
    lollms_model_name: Optional[str] = None
    tti_binding_model_name: Optional[str] = None
    iti_binding_model_name: Optional[str] = None
    tts_binding_model_name: Optional[str] = None
    stt_binding_model_name: Optional[str] = None
    ttv_binding_model_name: Optional[str] = None
    safe_store_vectorizer: Optional[str] = None
    active_personality_id: Optional[str] = None
    active_voice_id: Optional[str] = None
    last_discussion_id: Optional[str] = None
    llm_temperature: Optional[float] = None
    llm_top_k: Optional[int] = None
    llm_top_p: Optional[float] = None
    llm_repeat_penalty: Optional[float] = None
    llm_repeat_last_n: Optional[int] = None
    rag_top_k: Optional[int] = None
    max_rag_len: Optional[int] = None
    rag_n_hops: Optional[int] = None
    rag_min_sim_percent: Optional[float] = None
    rag_use_graph: Optional[bool] = None
    rag_graph_response_type: Optional[str] = None
    rag_retrieval_mode: Optional[str] = None
    rag_dense_weight: Optional[float] = None
    rag_bm25_weight: Optional[float] = None
    rag_graph_weight: Optional[float] = None
    rag_rrf_k: Optional[int] = None
    default_rag_chunk_size: Optional[int] = None
    default_rag_chunk_overlap: Optional[int] = None
    default_rag_metadata_mode: Optional[str] = None
    put_thoughts_in_context: Optional[bool] = None
    auto_title: Optional[bool] = None
    chat_active: Optional[bool] = None
    first_page: Optional[str] = None
    ai_response_language: Optional[str] = None
    force_ai_response_language: Optional[bool] = None
    fun_mode: Optional[bool] = None
    receive_notification_emails: Optional[bool] = None
    show_token_counter: Optional[bool] = None
    discussion_sorting_mode: Optional[str] = None
    discussion_sorting_order: Optional[str] = None
    is_searchable: Optional[bool] = None
    first_login_done: Optional[bool] = None
    data_zone: Optional[str] = None
    user_personal_info: Optional[str] = None
    share_personal_info_with_llm: Optional[bool] = None
    include_memory_date_in_context: Optional[bool] = None
    tell_llm_os: Optional[bool] = None
    share_dynamic_info_with_llm: Optional[bool] = None
    message_font_size: Optional[int] = None
    image_studio_prompt: Optional[str] = None
    image_studio_negative_prompt: Optional[str] = None
    image_studio_image_size: Optional[str] = None
    image_studio_n_images: Optional[int] = None
    image_studio_seed: Optional[int] = None
    image_studio_generation_params: Optional[Dict[str, Any]] = None
    image_generation_enabled: Optional[bool] = None
    image_generation_system_prompt: Optional[str] = None
    image_annotation_enabled: Optional[bool] = None
    image_editing_enabled: Optional[bool] = None
    inline_widgets_enabled: Optional[bool] = None
    office_tools_enabled: Optional[bool] = None
    powerpoint_enabled: Optional[bool] = None
    word_enabled: Optional[bool] = None
    excel_enabled: Optional[bool] = None
    enable_pptx_builder: Optional[bool] = None
    enable_pdf: Optional[bool] = None
    enable_powerbi: Optional[bool] = None
    enable_outlook: Optional[bool] = None
    enable_toolset_editing: Optional[bool] = None
    enable_skill_editing: Optional[bool] = None
    enable_toolsmith: Optional[bool] = None
    enable_skillmaker: Optional[bool] = None
    enable_code_execution: Optional[bool] = None
    allow_dynamic_tools: Optional[bool] = None
    compact_workspace_tree: Optional[bool] = None
    enable_generate_video: Optional[bool] = None
    enable_edit_video: Optional[bool] = None
    enable_generate_music: Optional[bool] = None
    enable_edit_music: Optional[bool] = None
    enable_synthesize_speech: Optional[bool] = None
    enable_stt: Optional[bool] = None
    suppress_images: Optional[bool] = None
    enable_vlm_query: Optional[bool] = None
    enable_computer_use: Optional[bool] = None
    orchestrator_mode: Optional[bool] = None
    dynamic_effort: Optional[bool] = None
    list_available_models: Optional[bool] = None
    prehydrate_rag: Optional[bool] = None
    enable_data_tools: Optional[bool] = None
    enable_episodic_memory: Optional[bool] = None
    enable_deep_memory_pulling: Optional[bool] = None
    enable_books: Optional[bool] = None
    auto_activate_artefacts: Optional[bool] = None
    forward_artefact_chunks: Optional[bool] = None
    enable_in_message_status: Optional[bool] = None
    clean_reasoning_at_save: Optional[bool] = None
    verbose: Optional[bool] = None
    debug: Optional[bool] = None
    debug_export: Optional[bool] = None
    activate_generated_images: Optional[bool] = None
    note_generation_enabled: Optional[bool] = None
    memory_enabled: Optional[bool] = None
    auto_memory_enabled: Optional[bool] = None
    skills_library_enabled: Optional[bool] = None
    skills_building_enabled: Optional[bool] = None
    form_building_enabled: Optional[bool] = None
    herd_mode_enabled: Optional[bool] = None
    herd_participants: Optional[List[Dict[str, str]]] = None
    herd_precode_participants: Optional[List[Dict[str, str]]] = None
    herd_postcode_participants: Optional[List[Dict[str, str]]] = None
    herd_rounds: Optional[int] = None
    herd_dynamic_mode: Optional[bool] = None
    herd_model_pool: Optional[List[Dict[str, str]]] = None
    reasoning_activation: Optional[bool] = None
    reasoning_effort: Optional[str] = None
    reasoning_summary: Optional[bool] = None
    max_image_width: Optional[int] = None
    max_image_height: Optional[int] = None
    compress_images: Optional[bool] = None
    image_compression_quality: Optional[int] = None
    google_api_key: Optional[str] = None
    google_cse_id: Optional[str] = None
    web_search_enabled: Optional[bool] = None
    web_search_providers: Optional[List[str]] = None
    web_search_deep_analysis: Optional[bool] = None
    street_view_enabled: Optional[bool] = None
    google_drive_enabled: Optional[bool] = None
    google_calendar_enabled: Optional[bool] = None
    google_gmail_enabled: Optional[bool] = None
    google_client_secret_json: Optional[str] = None
    scheduler_enabled: Optional[bool] = None
