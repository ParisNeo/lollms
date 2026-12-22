
# backend/db/models/social.py
from sqlalchemy import (
    Column, Integer, String,
    ForeignKey, UniqueConstraint,
    DateTime, Text, JSON, Boolean
)
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship
from sqlalchemy import Enum as SQLAlchemyEnum

from backend.db.base import Base, PostVisibility
from backend.db.models.group import Group


class PostLike(Base):
    __tablename__ = 'post_likes'
    user_id = Column(Integer, ForeignKey('users.id', ondelete="CASCADE"), primary_key=True)
    post_id = Column(Integer, ForeignKey('posts.id', ondelete="CASCADE"), primary_key=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint('user_id', 'post_id', name='uq_user_post_like'),)


class PostRepost(Base):
    """Native repost (boost) — a lighter, no-content alternative to a quote post."""
    __tablename__ = 'post_reposts'
    user_id = Column(Integer, ForeignKey('users.id', ondelete="CASCADE"), primary_key=True)
    post_id = Column(Integer, ForeignKey('posts.id', ondelete="CASCADE"), primary_key=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint('user_id', 'post_id', name='uq_user_post_repost'),)


class PostBookmark(Base):
    __tablename__ = 'post_bookmarks'
    user_id = Column(Integer, ForeignKey('users.id', ondelete="CASCADE"), primary_key=True)
    post_id = Column(Integer, ForeignKey('posts.id', ondelete="CASCADE"), primary_key=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint('user_id', 'post_id', name='uq_user_post_bookmark'),)


class CommentLike(Base):
    __tablename__ = 'comment_likes'
    user_id = Column(Integer, ForeignKey('users.id', ondelete="CASCADE"), primary_key=True)
    comment_id = Column(Integer, ForeignKey('comments.id', ondelete="CASCADE"), primary_key=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now())

    __table_args__ = (UniqueConstraint('user_id', 'comment_id', name='uq_user_comment_like'),)


class SocialNotification(Base):
    """Durable notification inbox for social events (like, reply, mention, follow, repost)."""
    __tablename__ = 'social_notifications'
    id = Column(Integer, primary_key=True, index=True)
    recipient_id = Column(Integer, ForeignKey('users.id', ondelete="CASCADE"), nullable=False, index=True)
    actor_id = Column(Integer, ForeignKey('users.id', ondelete="CASCADE"), nullable=True, index=True)
    kind = Column(String(32), nullable=False, index=True)  # like, reply, mention, follow, repost, quote, comment_like
    post_id = Column(Integer, ForeignKey('posts.id', ondelete="CASCADE"), nullable=True, index=True)
    comment_id = Column(Integer, ForeignKey('comments.id', ondelete="CASCADE"), nullable=True, index=True)
    preview = Column(Text, nullable=True)
    is_read = Column(Boolean, default=False, nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    actor = relationship("User", foreign_keys=[actor_id])


class Post(Base):
    __tablename__ = 'posts'
    id = Column(Integer, primary_key=True, index=True)
    author_id = Column(Integer, ForeignKey('users.id', ondelete="CASCADE"), nullable=False, index=True)
    group_id = Column(Integer, ForeignKey('user_groups.id', ondelete="CASCADE"), nullable=True, index=True)
    content = Column(Text, nullable=False)
    media = Column(JSON, nullable=True)
    visibility = Column(SQLAlchemyEnum(PostVisibility), nullable=False, default=PostVisibility.public, index=True)
    is_pinned = Column(Boolean, default=False, nullable=False, index=True)
    moderation_status = Column(String, default="pending", nullable=False, index=True)
    tags = Column(JSON, nullable=True)
    theme = Column(String, nullable=True, index=True)

    # --- X-style threading / quoting / analytics ---
    # A quote post references the post it quotes; a reply references its parent post.
    # Both use SET NULL so deleting the parent never cascades away its replies.
    repost_of_id = Column(Integer, ForeignKey('posts.id', ondelete="SET NULL"), nullable=True, index=True)
    reply_to_id = Column(Integer, ForeignKey('posts.id', ondelete="SET NULL"), nullable=True, index=True)
    view_count = Column(Integer, default=0, nullable=False, server_default='0')

    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    author = relationship("User", back_populates="posts")
    group = relationship("Group")
    comments = relationship("Comment", back_populates="post", cascade="all, delete-orphan")
    likes = relationship("PostLike", cascade="all, delete-orphan")
    repost_of = relationship("Post", remote_side=[id], foreign_keys=[repost_of_id], backref="quotes")


class Comment(Base):
    __tablename__ = 'comments'
    id = Column(Integer, primary_key=True, index=True)
    post_id = Column(Integer, ForeignKey('posts.id', ondelete="CASCADE"), nullable=False, index=True)
    author_id = Column(Integer, ForeignKey('users.id', ondelete="CASCADE"), nullable=False, index=True)
    parent_id = Column(Integer, ForeignKey('comments.id', ondelete="SET NULL"), nullable=True, index=True)
    content = Column(Text, nullable=False)
    moderation_status = Column(String, default="pending", nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    post = relationship("Post", back_populates="comments")
    author = relationship("User")
    parent = relationship("Comment", remote_side=[id], foreign_keys=[parent_id])
    likes = relationship("CommentLike", cascade="all, delete-orphan")
