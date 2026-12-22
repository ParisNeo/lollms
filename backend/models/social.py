
import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field, ConfigDict
from backend.db.base import PostVisibility
from .user import AuthorPublic


class PostBase(BaseModel):
    content: str
    visibility: PostVisibility = PostVisibility.public
    is_pinned: bool = False


class PostCreate(PostBase):
    content: str = Field(..., max_length=50000)
    media: Optional[List[Dict[str, Any]]] = None
    is_pinned: Optional[bool] = False
    reply_to_id: Optional[int] = None
    quote_of_id: Optional[int] = None


class PostUpdate(BaseModel):
    content: Optional[str] = Field(None, min_length=1, max_length=50000)
    visibility: Optional[PostVisibility] = None
    is_pinned: Optional[bool] = None


class CommentBase(BaseModel):
    content: str


class CommentCreate(CommentBase):
    content: str = Field(..., min_length=1, max_length=10000)
    parent_id: Optional[int] = None


class CommentPublic(CommentBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    post_id: Optional[int] = None
    parent_id: Optional[int] = None
    author: AuthorPublic
    created_at: datetime.datetime
    is_ai_generated: bool = False
    like_count: int = 0
    has_liked: bool = False
    reply_count: int = 0


class PostPublic(PostBase):
    model_config = ConfigDict(from_attributes=True)
    id: int
    author: AuthorPublic
    media: Optional[List[Dict[str, Any]]] = None
    visibility: PostVisibility
    is_pinned: bool = False
    is_ai_generated: bool = False
    tags: Optional[List[str]] = None
    theme: Optional[str] = None
    created_at: datetime.datetime
    updated_at: datetime.datetime
    comments: List[CommentPublic] = []
    like_count: int = 0
    has_liked: bool = False

    # --- X-style engagement + thread metadata ---
    repost_count: int = 0
    has_reposted: bool = False
    quote_count: int = 0
    reply_count: int = 0
    bookmark_count: int = 0
    has_bookmarked: bool = False
    view_count: int = 0

    reply_to_id: Optional[int] = None
    reply_to_author: Optional[AuthorPublic] = None
    repost_of_id: Optional[int] = None
    repost_of: Optional["PostPublic"] = None
    reposted_by: Optional[AuthorPublic] = None


class TimelinePage(BaseModel):
    posts: List[PostPublic] = []
    next_cursor: Optional[str] = None
    has_more: bool = False


class SocialNotificationPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    kind: str
    post_id: Optional[int] = None
    comment_id: Optional[int] = None
    preview: Optional[str] = None
    is_read: bool = False
    created_at: datetime.datetime
    actor: Optional[AuthorPublic] = None


class SocialProfilePublic(BaseModel):
    user: AuthorPublic
    bio: Optional[str] = None
    followers_count: int = 0
    following_count: int = 0
    post_count: int = 0
    is_following: bool = False
    follows_you: bool = False
    friendship_status: Optional[str] = None
    joined_at: Optional[datetime.datetime] = None


class SocialUserSuggestion(BaseModel):
    user: AuthorPublic
    bio: Optional[str] = None
    followers_count: int = 0
    is_following: bool = False


class TrendingItem(BaseModel):
    kind: str  # 'tag' | 'theme'
    value: str
    post_count: int = 0
    engagement: int = 0


class GeneratePostDraftRequest(BaseModel):
    topic: str = Field(..., min_length=2, max_length=2000, description="The topic, brief, or request for the post.")
    use_websearch: bool = Field(default=False, description="Whether to fetch real-time web search information to back the post.")
    search_provider: Optional[str] = Field(default="ddg", description="Search provider: 'ddg', 'google', or 'arxiv'")
    tone: Optional[str] = Field(default="engaging", description="Tone of the post: 'engaging', 'informative', 'humorous', 'technical', or 'concise'")
    include_hashtags: bool = Field(default=True, description="Whether to include relevant hashtags.")


class GeneratePostDraftResponse(BaseModel):
    content: str
    sources: Optional[List[str]] = Field(default_factory=list)
    tools_used: Optional[List[str]] = Field(default_factory=list)


class TagSuggestionResponse(BaseModel):
    tags: List[str] = Field(default_factory=list)
    theme: Optional[str] = None


class ThemeSummary(BaseModel):
    theme: str
    count: int
