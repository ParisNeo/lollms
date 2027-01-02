# backend/db/models/user.py
from sqlalchemy import (
    Column, BigInteger, Integer, String, Boolean,
    ForeignKey, UniqueConstraint, CheckConstraint,
    DateTime, Float, Date, Text, JSON
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from sqlalchemy import Enum as SQLAlchemyEnum

from backend.security import pwd_context
from backend.db.base import Base, FriendshipStatus, follows_table, user_group_link
from backend.db.models.discussion import SharedDiscussionLink
from backend.db.models.memory import UserMemory
from backend.db.models.discussion_group import DiscussionGroup
from backend.db.models.connections import WebSocketConnection
from backend.db.models.voice import UserVoice
from backend.db.models.image import UserImage, ImageAlbum

class User(Base):
    __tablename__ = "users"
    # Account taxonomy (see backend/account_types.py): "human" (default),
    # "mesh" (peer instance bucket) or "agent" (AI/bot identity). Service
    # principals share quota/metering but cannot log into the WebUI.
    account_type = Column(String(16), nullable=False, default="human", server_default="human")
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True, nullable=False)
    preferred_name = Column(String, nullable=True)
    hashed_password = Column(String, nullable=False)
    external_id = Column(String, unique=True, index=True, nullable=True)
    is_admin = Column(Boolean, default=False, server_default='0')
    is_moderator = Column(Boolean, default=False, nullable=False, server_default='0')
    is_active = Column(Boolean, default=True, nullable=False, index=True, server_default='1')
    
    status = Column(String, default="active", nullable=False, index=True, server_default="'active'") 

    created_at = Column(DateTime(timezone=True), server_default=func.now())
    last_activity_at = Column(DateTime(timezone=True), nullable=True, index=True)
    password_changed_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=True)
    activation_token = Column(String, nullable=True, index=True, unique=True)
    password_reset_token = Column(String, nullable=True, unique=True, index=True)
    reset_token_expiry = Column(DateTime, nullable=True)
    email_verification_code = Column(String, nullable=True)
    email_verification_code_expiry = Column(DateTime(timezone=True), nullable=True)
    email_verification_token = Column(String, nullable=True, unique=True, index=True)
    first_name = Column(String, nullable=True)
    family_name = Column(String, nullable=True)
    email = Column(String, nullable=True, index=True, unique=True)
    birth_date = Column(Date, nullable=True)
    icon = Column(Text, nullable=True)
    receive_notification_emails = Column(Boolean, default=True, nullable=False, server_default='1')
    is_searchable = Column(Boolean, default=True, nullable=False, index=True, server_default='1')
    first_login_done = Column(Boolean, default=False, nullable=False, server_default='0')
    total_logins = Column(Integer, default=0, nullable=False, server_default='0')
    
    data_zone = Column(Text, nullable=True)
    user_personal_info = Column(Text, nullable=True)
    share_personal_info_with_llm = Column(Boolean, default=False, nullable=False, server_default='0')
    
    coding_style_constraints = Column(Text, nullable=True)
    programming_language_preferences = Column(Text, nullable=True)
    tell_llm_os = Column(Boolean, default=False, nullable=False, server_default='0')
    share_dynamic_info_with_llm = Column(Boolean, default=True, nullable=False, server_default='1')
    message_font_size = Column(Integer, default=14, nullable=False, server_default='14')
    last_discussion_id = Column(String, nullable=True)
    
    image_studio_prompt = Column(Text, nullable=True)
    image_studio_negative_prompt = Column(Text, nullable=True)
    image_studio_image_size = Column(String, default="1024x1024", server_default="'1024x1024'")
    image_studio_n_images = Column(Integer, default=1, server_default='1')
    image_studio_seed = Column(Integer, default=-1, server_default='-1')
    image_studio_generation_params = Column(JSON, nullable=True)
    
    image_generation_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    image_generation_system_prompt = Column(Text, nullable=True)
    image_annotation_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    image_editing_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    inline_widgets_enabled = Column(Boolean, default=True, nullable=False, server_default='1')
    office_tools_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    powerpoint_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    word_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    excel_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    
    # Generation tools
    activate_generated_images = Column(Boolean, default=False, nullable=False, server_default='0')
    note_generation_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    memory_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    auto_memory_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    skills_library_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    skills_building_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    form_building_enabled = Column(Boolean, default=True, nullable=False, server_default='1')

    # Reasoning
    reasoning_activation = Column(Boolean, default=False, nullable=True, server_default='0')
    reasoning_effort = Column(String, nullable=True)
    reasoning_summary = Column(Boolean, default=False, nullable=True, server_default='0')
    rlm_enabled = Column(Boolean, default=False, nullable=False, server_default='0')

    # Artefacts Generation
    artefacts_enabled = Column(Boolean, default=True, nullable=False, server_default='1')

    # Herd Mode Settings
    herd_mode_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    herd_participants = Column(JSON, nullable=True) # Legacy/Fallback list
    herd_precode_participants = Column(JSON, nullable=True) # List of {model: str, personality: str}
    herd_postcode_participants = Column(JSON, nullable=True) # List of {model: str, personality: str}
    herd_rounds = Column(Integer, default=2, nullable=False, server_default='2')
    
    # New Dynamic Herd Settings
    herd_dynamic_mode = Column(Boolean, default=False, nullable=False, server_default='0')
    herd_model_pool = Column(JSON, nullable=True) # List of {model: str, description: str}

    # ──────────────────────────────────────────────────────────────────────
    # Extended Lollms Discussion.chat() flags (exposed via ChatInput > Capabilities)
    # ──────────────────────────────────────────────────────────────────────
    # Artefacts
    auto_activate_artefacts = Column(Boolean, default=True, nullable=False, server_default='1')
    enable_books = Column(Boolean, default=False, nullable=False, server_default='0')
    # Memory
    enable_episodic_memory = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_deep_memory_pulling = Column(Boolean, default=False, nullable=False, server_default='0')
    # Knowledge
    prehydrate_rag = Column(Boolean, default=True, nullable=False, server_default='1')
    enable_data_tools = Column(Boolean, default=True, nullable=False, server_default='1')
    compact_workspace_tree = Column(Boolean, default=False, nullable=False, server_default='0')
    # Code / Tools (security-sensitive)
    enable_code_execution = Column(Boolean, default=False, nullable=False, server_default='0')
    auto_approve_python = Column(Boolean, default=False, nullable=False, server_default='0')
    allow_dynamic_tools = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_vlm_query = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_computer_use = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_pptx_builder = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_pdf = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_powerbi = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_outlook = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_toolset_editing = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_skill_editing = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_toolsmith = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_skillmaker = Column(Boolean, default=False, nullable=False, server_default='0')
    # Media generation
    enable_generate_video = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_edit_video = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_generate_music = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_edit_music = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_synthesize_speech = Column(Boolean, default=False, nullable=False, server_default='0')
    enable_stt = Column(Boolean, default=False, nullable=False, server_default='0')
    # Vision
    suppress_images = Column(Boolean, default=False, nullable=False, server_default='0')
    # Orchestration / advanced
    orchestrator_mode = Column(Boolean, default=False, nullable=False, server_default='0')
    dynamic_effort = Column(Boolean, default=False, nullable=False, server_default='0')
    list_available_models = Column(Boolean, default=False, nullable=False, server_default='0')
    # Diagnostics / streaming verbosity
    forward_artefact_chunks = Column(Boolean, default=True, nullable=False, server_default='1')
    enable_in_message_status = Column(Boolean, default=True, nullable=False, server_default='1')
    clean_reasoning_at_save = Column(Boolean, default=True, nullable=False, server_default='1')
    verbose = Column(Boolean, default=False, nullable=False, server_default='0')
    debug = Column(Boolean, default=False, nullable=False, server_default='0')
    debug_export = Column(Boolean, default=False, nullable=False, server_default='0')


    max_image_width = Column(Integer, default=-1, nullable=True, server_default='-1')
    max_image_height = Column(Integer, default=-1, nullable=True, server_default='-1')
    compress_images = Column(Boolean, default=False, nullable=False, server_default='0')
    image_compression_quality = Column(Integer, default=85, nullable=False, server_default='85')
    
    google_api_key = Column(String, nullable=True)
    google_cse_id = Column(String, nullable=True)
    web_search_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    web_search_providers = Column(JSON, nullable=False, server_default='["google"]') # NEW COLUMN
    web_search_deep_analysis = Column(Boolean, default=False, nullable=False, server_default='0')
    street_view_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    scheduler_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    google_drive_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    google_calendar_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    google_gmail_enabled = Column(Boolean, default=False, nullable=False, server_default='0')
    mcp_access_info = Column(JSON, nullable=True)
    # Per-user LCP toolset configuration: {library: {"fields": {...},
    # "secret_refs": {...}}}. Credential *values* never live here — only the
    # tenant-vault secret key (see backend/toolset_config.py).
    toolset_configs = Column(JSON, nullable=True)

    # ──────────────────────────────────────────────────────────────────────
    # Token quota (per-user rate limiting on input/output token consumption).
    # ``NULL`` on the numeric columns means "inherit the global default"; a
    # value of ``0`` means "unlimited" for that direction. ``token_quota_exempt``
    # removes the user from quota enforcement entirely.
    # ──────────────────────────────────────────────────────────────────────
    token_quota_exempt = Column(Boolean, default=False, nullable=False, server_default='0')
    token_quota_enabled = Column(Boolean, nullable=True)
    token_quota_input_max = Column(Integer, nullable=True)
    token_quota_output_max = Column(Integer, nullable=True)
    token_quota_period = Column(String, nullable=True)

    # ──────────────────────────────────────────────────────────────────────
    # Disk-space quota (per-user storage limit on the user's data folder).
    # ``NULL`` limit means "inherit the global default"; ``0`` = unlimited.
    # ``disk_quota_exempt`` removes the user from enforcement entirely.
    # ──────────────────────────────────────────────────────────────────────
    disk_quota_exempt = Column(Boolean, default=False, nullable=False, server_default='0')
    disk_quota_enabled = Column(Boolean, nullable=True)
    disk_quota_limit_bytes = Column(BigInteger, nullable=True)

    posts = relationship("Post", back_populates="author", cascade="all, delete-orphan")
    
    following = relationship(
        'User',
        secondary=follows_table,
        primaryjoin='User.id==follows.c.follower_id',
        secondaryjoin='User.id==follows.c.following_id',
        backref='followers'
    )

    api_keys = relationship("OpenAIAPIKey", back_populates="user", cascade="all, delete-orphan")
    memories = relationship("UserMemory", back_populates="owner", cascade="all, delete-orphan", foreign_keys="[UserMemory.owner_user_id]")
    discussion_groups = relationship("DiscussionGroup", back_populates="owner", cascade="all, delete-orphan")

    notes = relationship("Note", back_populates="owner", cascade="all, delete-orphan")
    note_groups = relationship("NoteGroup", back_populates="owner", cascade="all, delete-orphan")
    skills = relationship("Skill", back_populates="owner", cascade="all, delete-orphan")

    lollms_model_name = Column(String, nullable=True)
    tti_binding_model_name = Column(String, nullable=True)
    iti_binding_model_name = Column(String, nullable=True)
    tti_models_config = Column(JSON, nullable=True)
    tts_binding_model_name = Column(String, nullable=True)
    tts_models_config = Column(JSON, nullable=True)
    stt_binding_model_name = Column(String, nullable=True)
    stt_models_config = Column(JSON, nullable=True)
    ttv_binding_model_name = Column(String, nullable=True)
    ttv_models_config = Column(JSON, nullable=True)
    safe_store_vectorizer = Column(String, nullable=True)
    active_personality_id = Column(String, ForeignKey("personalities.id", name="fk_user_active_personality", ondelete="SET NULL"), nullable=True)
    active_voice_id = Column(String, ForeignKey("user_voices.id", ondelete="SET NULL"), nullable=True)
    llm_temperature = Column(Float, nullable=True)
    llm_top_k = Column(Integer, nullable=True)
    llm_top_p = Column(Float, nullable=True)
    llm_repeat_penalty = Column(Float, nullable=True)
    llm_repeat_last_n = Column(Integer, nullable=True)




    put_thoughts_in_context = Column(Boolean, default=False, nullable=False, server_default='0')
    include_memory_date_in_context = Column(Boolean, default=False, nullable=False, server_default='0')
    discussion_sorting_mode = Column(String, default="date", nullable=False, server_default="'date'") 
    discussion_sorting_order = Column(String, default="desc", nullable=False, server_default="'desc'") # 'asc' or 'desc'

    rag_top_k = Column(Integer, nullable=True)
    max_rag_len = Column(Integer, nullable=True)
    rag_n_hops = Column(Integer, nullable=True)
    rag_min_sim_percent = Column(Float, nullable=True)
    rag_use_graph = Column(Boolean, default=False, nullable=True, server_default='0')
    rag_graph_response_type = Column(String, default="chunks_summary", nullable=True, server_default='chunks_summary')
    rag_retrieval_mode = Column(String, default="hybrid", nullable=True, server_default="'hybrid'")
    rag_dense_weight = Column(Float, default=0.5, nullable=True, server_default='0.5')
    rag_bm25_weight = Column(Float, default=0.5, nullable=True, server_default='0.5')
    rag_graph_weight = Column(Float, default=0.3, nullable=True, server_default='0.3')
    rag_rrf_k = Column(Integer, default=60, nullable=True, server_default='60')

    default_rag_chunk_size = Column(Integer, default=2048, nullable=True, server_default='2048')
    default_rag_chunk_overlap = Column(Integer, default=256, nullable=True, server_default='256')
    default_rag_metadata_mode = Column(String, default="none", nullable=True, server_default="'none'")

    auto_title = Column(Boolean, default=False, nullable=False, server_default='0')
    chat_active = Column(Boolean, default=True, nullable=False, server_default='1')
    first_page = Column(String, default="feed", nullable=False, server_default="'feed'")
    ai_response_language = Column(String, default="auto", nullable=True, server_default="'auto'")
    force_ai_response_language = Column(Boolean, default=False, nullable=False, server_default='0')
    fun_mode = Column(Boolean, default=False, nullable=True, server_default='0')
    show_token_counter = Column(Boolean, default=True, nullable=False, server_default='1')
    
    starred_discussions = relationship("UserStarredDiscussion", back_populates="user", cascade="all, delete-orphan")
    message_grades = relationship("UserMessageGrade", back_populates="user", cascade="all, delete-orphan")
    owned_datastores = relationship("DataStore", back_populates="owner", cascade="all, delete-orphan")
    received_shared_datastores_links = relationship("SharedDataStoreLink", foreign_keys="[SharedDataStoreLink.shared_with_user_id]", back_populates="shared_with_user", cascade="all, delete-orphan")
    owned_personalities = relationship("Personality", foreign_keys="[Personality.owner_user_id]", back_populates="owner", cascade="all, delete-orphan")
    active_personality = relationship("Personality", foreign_keys=[active_personality_id])
    
    voices = relationship("UserVoice", back_populates="owner", cascade="all, delete-orphan", foreign_keys="[UserVoice.owner_user_id]")
    active_voice = relationship("UserVoice", foreign_keys=[active_voice_id])
    images = relationship("UserImage", back_populates="owner", cascade="all, delete-orphan", foreign_keys="[UserImage.owner_user_id]")
    image_albums = relationship("ImageAlbum", back_populates="owner", cascade="all, delete-orphan")

    personal_mcps = relationship("MCP", back_populates="owner", cascade="all, delete-orphan")
    personal_apps = relationship("App", back_populates="owner", cascade="all, delete-orphan")
    
    owned_shared_discussions = relationship("SharedDiscussionLink", foreign_keys=[SharedDiscussionLink.owner_user_id], back_populates="owner", cascade="all, delete-orphan")
    received_shared_discussions = relationship("SharedDiscussionLink", foreign_keys=[SharedDiscussionLink.shared_with_user_id], back_populates="shared_with_user", cascade="all, delete-orphan")

    connections = relationship("WebSocketConnection", back_populates="user", cascade="all, delete-orphan")

    groups = relationship("Group", secondary=user_group_link, back_populates="members")

    __table_args__ = (CheckConstraint(rag_graph_response_type.in_(['graph_only', 'chunks_summary', 'full']), name='ck_rag_graph_response_type_valid'), UniqueConstraint('email', name='uq_user_email'),)
    
    def verify_password(self, plain_password):
        return pwd_context.verify(plain_password, self.hashed_password)


class UserStarredDiscussion(Base):
    __tablename__ = "user_starred_discussions"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    discussion_id = Column(String, nullable=False, index=True)
    user = relationship("User", back_populates="starred_discussions")
    __table_args__ = (UniqueConstraint('user_id', 'discussion_id', name='uq_user_discussion_star'),)

class UserMessageGrade(Base):
    __tablename__ = "user_message_grades"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    discussion_id = Column(String, nullable=False, index=True)
    message_id = Column(String, nullable=False, index=True)
    grade = Column(Integer, nullable=False, default=0)
    user = relationship("User", back_populates="message_grades")
    __table_args__ = (UniqueConstraint('user_id', 'discussion_id', 'message_id', name='uq_user_message_grade'),)

class Friendship(Base):
    __tablename__ = "friendships"
    id = Column(Integer, primary_key=True, index=True)
    user1_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    user2_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(SQLAlchemyEnum(FriendshipStatus), nullable=False, default=FriendshipStatus.PENDING, index=True)
    action_user_id = Column(Integer, ForeignKey("users.id"), nullable=True) 
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    user1 = relationship("User", foreign_keys=[user1_id], backref="sent_friend_requests_or_friendships")
    user2 = relationship("User", foreign_keys=[user2_id], backref="received_friend_requests_or_friendships")
    action_user = relationship("User", foreign_keys=[action_user_id])
    __table_args__ = (UniqueConstraint('user1_id', 'user2_id', name='uq_friendship_pair'),)
