from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, List, Dict, Any
import datetime

class ImageAlbumBase(BaseModel):
    name: str

class ImageAlbumCreate(ImageAlbumBase):
    pass

class ImageAlbumUpdate(ImageAlbumBase):
    pass

class ImageAlbumPublic(ImageAlbumBase):
    model_config = ConfigDict(from_attributes=True)
    id: str
    owner_user_id: int
    created_at: datetime.datetime
    updated_at: datetime.datetime

class UserImagePublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    filename: str
    prompt: Optional[str] = None
    negative_prompt: Optional[str] = None
    model: Optional[str] = None
    seed: Optional[int] = None
    generation_params: Optional[Dict[str, Any]] = None
    created_at: datetime.datetime
    discussion_id: Optional[str] = None
    width: Optional[int] = None
    height: Optional[int] = None
    album_id: Optional[str] = None

class PaginatedUserImages(BaseModel):
    items: List[UserImagePublic]
    total: int
    page: int
    page_size: int
    total_pages: int

class MoveImagesToDiscussionBatchRequest(BaseModel):
    image_ids: List[str]
    discussion_id: str

class ImageGenerationRequest(BaseModel):
    prompt: str
    negative_prompt: Optional[str] = ""
    model: Optional[str] = None
    n: int = Field(default=1, ge=1, le=10)
    size: Optional[str] = "1024x1024"
    width: Optional[int] = None
    height: Optional[int] = None
    seed: Optional[int] = -1
    sampler_name: Optional[str] = None
    steps: Optional[int] = None
    cfg_scale: Optional[float] = None

class MoveImageToDiscussionRequest(BaseModel):
    discussion_id: str

class MoveImageToAlbumRequest(BaseModel):
    album_id: Optional[str] = None

class ImageEditRequest(BaseModel):
    image_ids: Optional[List[str]] = None
    base_image_b64: Optional[str] = None
    prompt: str
    negative_prompt: Optional[str] = None
    mask: Optional[str] = None
    model: Optional[str] = None
    seed: Optional[int] = -1
    sampler_name: Optional[str] = None
    steps: Optional[int] = None
    cfg_scale: Optional[float] = None
    width: Optional[int] = None
    height: Optional[int] = None
    # When set, the edited result is stored inside this discussion workspace
    # (e.g. a Character Studio folder) instead of the global gallery.
    discussion_id: Optional[str] = None

class ImagePromptEnhancementRequest(BaseModel):
    prompt: str
    negative_prompt: Optional[str] = ""
    model: Optional[str] = None
    target: str = "both"
    instructions: Optional[str] = None
    image_b64s: Optional[List[str]] = None
    mode: str = "description"

class ImagePromptEnhancementResponse(BaseModel):
    prompt: Optional[str] = None
    negative_prompt: Optional[str] = None

class SaveCanvasRequest(BaseModel):
    base_image_b64: Optional[str] = None
    drawing_b64: Optional[str] = None
    prompt: str
    model: Optional[str] = None
    width: int
    height: int
    bg_color: str = "#FFFFFF"

class TimelapseKeyframe(BaseModel):
    prompt: str
    duration: float = 2.0

class TimelapseRequest(BaseModel):
    keyframes: List[TimelapseKeyframe]
    negative_prompt: Optional[str] = ""
    model: Optional[str] = None
    width: int = 512
    height: int = 512
    fps: int = 24
    transition_duration: float = 1.0
    seed: Optional[int] = -1
