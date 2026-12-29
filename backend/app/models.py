"""数据模型：15 张基础表 + 会员体系 5 张表（member_levels / member_entitlements / level_entitlements / user_memberships / user_sessions）。

users / courses / chapters / orders / pay_callbacks / learn_progress / site_settings /
bean_ledger / resources / resource_unlocks / skills / skill_unlocks / audit_log / projects / blog_posts
"""
from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from .db import Base
from .security import utcnow


class Role:
    ADMIN = "admin"
    USER = "user"


class UserStatus:
    ACTIVE = "active"
    DISABLED = "disabled"


class CourseType:
    VIDEO = "video"
    ARTICLE = "article"
    ALL = (VIDEO, ARTICLE)


class MaterialCategory:
    TOOL = "tool"       # 工具：名称 / 介绍 / 链接
    DOC = "doc"         # 学习资料：名称 / 介绍 / 链接
    PROMPT = "prompt"   # 提示词：标题 / 提示词内容
    ALL = (TOOL, DOC, PROMPT)


class ContentStatus:
    DRAFT = "draft"
    ON = "on"  # 课程 / 资源上架状态；技能包用 published
    OFF = "off"
    PUBLISHED = "published"


class OrderStatus:
    PENDING = 0
    PAID = 1
    REFUNDED = 2
    CLOSED = 3


class OrderType:
    COURSE = "course"
    MEMBER = "member"
    CAMP = "camp"


class CampEnrollStatus:
    ACTIVE = "active"
    COMPLETED = "completed"
    CANCELLED = "cancelled"


class OrderSource:
    ONLINE = "online"
    OFFLINE = "offline"


class PeriodType:
    YEARLY = "yearly"
    LIFETIME = "lifetime"


class SessionRevokeReason:
    LOGOUT = "logout"
    KICKED_LIMIT = "kicked_limit"
    KICKED_ADMIN = "kicked_admin"


class BizType:
    REGISTER = "register"
    CHECKIN = "checkin"
    RESOURCE_UNLOCK = "resource_unlock"
    SKILL_UNLOCK = "skill_unlock"
    ADMIN_ADJUST = "admin_adjust"


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    sso_sub: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    nickname: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    avatar: Mapped[str | None] = mapped_column(String(512), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    role: Mapped[str] = mapped_column(String(16), nullable=False, default=Role.USER)
    beans: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=UserStatus.ACTIVE)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Skill(Base):
    """Agent 技能包（展示介绍对象；可为免费或效率豆购买）。"""

    __tablename__ = "skills"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    icon: Mapped[str | None] = mapped_column(String(512), nullable=True)
    cover: Mapped[str | None] = mapped_column(String(512), nullable=True)
    color: Mapped[str] = mapped_column(String(16), nullable=False, default="#DCEBFF")
    summary: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    description_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    use_cases: Mapped[str] = mapped_column(Text, nullable=False, default="")  # 每行一条
    install_guide: Mapped[str] = mapped_column(Text, nullable=False, default="")
    tags: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    version: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    source_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    price_beans: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    file_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_name: Mapped[str | None] = mapped_column(String(255), nullable=True)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    file_ext: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ContentStatus.DRAFT)
    view_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    cover: Mapped[str | None] = mapped_column(String(512), nullable=True)
    type: Mapped[str] = mapped_column(String(16), nullable=False, default=CourseType.VIDEO)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    member_free: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)  # 会员免费看课
    member_free_level: Mapped[int] = mapped_column(Integer, nullable=False, default=1)  # 最低会员 rank：1=VIP 起，2=共创者起
    intro: Mapped[str] = mapped_column(Text, nullable=False, default="")
    valid_days: Mapped[int] = mapped_column(Integer, nullable=False, default=0)  # 0 = 永久
    trial_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    trial_chapters: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    skill_id: Mapped[int | None] = mapped_column(ForeignKey("skills.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ContentStatus.DRAFT)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Chapter(Base):
    __tablename__ = "chapters"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    course_id: Mapped[int] = mapped_column(ForeignKey("courses.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    type: Mapped[str] = mapped_column(String(16), nullable=False, default=CourseType.VIDEO)
    video_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    duration_sec: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    is_trial: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ChapterMaterial(Base):
    __tablename__ = "chapter_materials"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("chapters.id"), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(16), nullable=False, default=MaterialCategory.TOOL)
    name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    intro: Mapped[str] = mapped_column(Text, nullable=False, default="")
    url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Order(Base):
    __tablename__ = "orders"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id"), nullable=True, index=True)
    camp_id: Mapped[int | None] = mapped_column(ForeignKey("camps.id"), nullable=True, index=True)
    order_type: Mapped[str] = mapped_column(String(16), nullable=False, default=OrderType.COURSE, index=True)  # course / member / camp
    level_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    period_type: Mapped[str | None] = mapped_column(String(16), nullable=True)  # yearly / lifetime
    amount_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[int] = mapped_column(Integer, nullable=False, default=OrderStatus.PENDING, index=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default=OrderSource.ONLINE, index=True)  # online / offline
    operator_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    remark: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    voucher_key: Mapped[str | None] = mapped_column(String(255), nullable=True)
    code_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class PayCallback(Base):
    __tablename__ = "pay_callbacks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_no: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    trade_no: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    raw_body: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class LearnProgress(Base):
    __tablename__ = "learn_progress"
    __table_args__ = (UniqueConstraint("user_id", "chapter_id", name="uq_progress_user_chapter"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    chapter_id: Mapped[int] = mapped_column(ForeignKey("chapters.id"), nullable=False, index=True)
    max_second: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class SiteSetting(Base):
    __tablename__ = "site_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, nullable=False, default="")


class BeanLedger(Base):
    __tablename__ = "bean_ledger"
    __table_args__ = (UniqueConstraint("user_id", "biz_type", "biz_id", name="uq_bean_user_biz"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    delta: Mapped[int] = mapped_column(Integer, nullable=False)
    balance_after: Mapped[int] = mapped_column(Integer, nullable=False)
    biz_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    biz_id: Mapped[str] = mapped_column(String(64), nullable=False)
    remark: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)


class Resource(Base):
    __tablename__ = "resources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cover: Mapped[str | None] = mapped_column(String(512), nullable=True)
    file_key: Mapped[str] = mapped_column(String(255), nullable=False)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    file_ext: Mapped[str] = mapped_column(String(16), nullable=False, default="")
    price_beans: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id"), nullable=True, index=True)
    skill_id: Mapped[int | None] = mapped_column(ForeignKey("skills.id"), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ContentStatus.DRAFT)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    download_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class ResourceUnlock(Base):
    __tablename__ = "resource_unlocks"
    __table_args__ = (UniqueConstraint("user_id", "resource_id", name="uq_resource_unlock"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    resource_id: Mapped[int] = mapped_column(ForeignKey("resources.id"), nullable=False, index=True)
    beans_cost: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class SkillUnlock(Base):
    __tablename__ = "skill_unlocks"
    __table_args__ = (UniqueConstraint("user_id", "skill_id", name="uq_skill_unlock"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    skill_id: Mapped[int] = mapped_column(ForeignKey("skills.id"), nullable=False, index=True)
    beans_cost: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class Project(Base):
    """ShortcutSSO 生态中已上线的项目（前台「项目」页卡片，点击直达项目链接）。"""

    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    tagline: Mapped[str] = mapped_column(String(160), nullable=False, default="")
    description: Mapped[str] = mapped_column(Text, nullable=False, default="")
    url: Mapped[str] = mapped_column(String(512), nullable=False)
    icon: Mapped[str | None] = mapped_column(String(512), nullable=True)  # 图片 URL；为空时用 emoji
    emoji: Mapped[str] = mapped_column(String(16), nullable=False, default="🚀")
    color: Mapped[str] = mapped_column(String(16), nullable=False, default="#DCEBFF")
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    tags: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ContentStatus.PUBLISHED)  # published / hidden
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    click_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class Camp(Base):
    """行动营（固定开营结营的陪跑训练营）。"""
    __tablename__ = "camps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    slug: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)
    cover: Mapped[str | None] = mapped_column(String(512), nullable=True)
    color: Mapped[str] = mapped_column(String(16), nullable=False, default="#DCEBFF")
    summary: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    description_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    enroll_start_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    enroll_end_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    start_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    end_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    capacity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    member_free: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    member_free_level: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ContentStatus.DRAFT)
    featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CampLesson(Base):
    __tablename__ = "camp_lessons"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camp_id: Mapped[int] = mapped_column(ForeignKey("camps.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    summary: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    start_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    course_id: Mapped[int | None] = mapped_column(ForeignKey("courses.id"), nullable=True)
    chapter_id: Mapped[int | None] = mapped_column(ForeignKey("chapters.id"), nullable=True)
    link_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    link_label: Mapped[str | None] = mapped_column(String(60), nullable=True)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class CampAssignment(Base):
    __tablename__ = "camp_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camp_id: Mapped[int] = mapped_column(ForeignKey("camps.id"), nullable=False, index=True)
    lesson_id: Mapped[int] = mapped_column(ForeignKey("camp_lessons.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    description_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    deliverable_hint: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    due_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class CampEnrollment(Base):
    __tablename__ = "camp_enrollments"
    __table_args__ = (UniqueConstraint("camp_id", "user_id", name="uq_camp_enrollment"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camp_id: Mapped[int] = mapped_column(ForeignKey("camps.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    order_id: Mapped[int | None] = mapped_column(ForeignKey("orders.id"), nullable=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False, default="free")  # free / paid / member / admin
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=CampEnrollStatus.ACTIVE, index=True)
    joined_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    remark: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class CampSubmission(Base):
    __tablename__ = "camp_submissions"
    __table_args__ = (UniqueConstraint("assignment_id", "user_id", name="uq_camp_submission"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camp_id: Mapped[int] = mapped_column(ForeignKey("camps.id"), nullable=False, index=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey("camp_assignments.id"), nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    images: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    link_url: Mapped[str | None] = mapped_column(String(512), nullable=True)
    is_late: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    mentor_comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    commented_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    commented_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class CampAnnouncement(Base):
    __tablename__ = "camp_announcements"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    camp_id: Mapped[int] = mapped_column(ForeignKey("camps.id"), nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ContentStatus.DRAFT)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class BlogPost(Base):
    """博客文章（前台 /blog 列表、/blog/{slug} 详情；后台「博客」模块维护）。"""

    __tablename__ = "blog_posts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(150), nullable=False)
    slug: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    summary: Mapped[str] = mapped_column(String(300), nullable=False, default="")
    content_md: Mapped[str] = mapped_column(Text, nullable=False, default="")
    cover: Mapped[str | None] = mapped_column(String(512), nullable=True)
    emoji: Mapped[str] = mapped_column(String(16), nullable=False, default="📝")
    tags: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    author: Mapped[str] = mapped_column(String(60), nullable=False, default="ShortcutLearning")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default=ContentStatus.DRAFT)  # draft / published
    featured: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    view_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    published_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    actor_user_id: Mapped[int | None] = mapped_column(Integer, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(64), nullable=False, default="")
    detail: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False, index=True)


class MemberLevel(Base):
    """会员等级卡：同一 rank 可有多行（多张卡），rank 决定权益等级。1=VIP，2=共创者。"""

    __tablename__ = "member_levels"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=1, index=True)
    subtitle: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    period_type: Mapped[str] = mapped_column(String(16), nullable=False, default=PeriodType.YEARLY)  # yearly / lifetime
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="on")  # on / off
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow, nullable=False)


class MemberEntitlement(Base):
    """权益字典：code 主键；enabled=1 表示该功能已实现并参与后端真实鉴权。"""

    __tablename__ = "member_entitlements"

    code: Mapped[str] = mapped_column(String(40), primary_key=True)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    sort: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class LevelEntitlement(Base):
    """等级权益：(rank, code)，语义为 rank 及以上享有；text_only=1 仅展示不鉴权。"""

    __tablename__ = "level_entitlements"
    __table_args__ = (UniqueConstraint("rank", "code", name="uq_level_entitlement"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=0, index=True)
    code: Mapped[str] = mapped_column(ForeignKey("member_entitlements.code", ondelete="CASCADE"), nullable=False, index=True)
    text_only: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    custom_text: Mapped[str] = mapped_column(String(120), nullable=False, default="")


class UserMembership(Base):
    """用户会员记录：每次开通/续费一条；权益鉴权只看未撤销、已生效且未过期的最大 rank。"""

    __tablename__ = "user_memberships"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    level_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    level_name: Mapped[str] = mapped_column(String(60), nullable=False, default="")
    rank: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    period_type: Mapped[str] = mapped_column(String(16), nullable=False, default=PeriodType.YEARLY)
    start_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    expire_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # NULL = 终身
    source: Mapped[str] = mapped_column(String(16), nullable=False, default=OrderSource.ONLINE)
    order_id: Mapped[int | None] = mapped_column(Integer, nullable=True, unique=True)
    operator_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    remark: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)


class UserSession(Base):
    """服务端登录会话：同一 (user_id, device_id) 只占一个终端名额。"""

    __tablename__ = "user_sessions"
    __table_args__ = (UniqueConstraint("user_id", "device_id", name="uq_session_user_device"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False, index=True)
    sid_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False)
    device_label: Mapped[str] = mapped_column(String(120), nullable=False, default="")
    ip: Mapped[str] = mapped_column(String(45), nullable=False, default="")
    user_agent: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    last_active_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    expire_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    revoked_reason: Mapped[str] = mapped_column(String(32), nullable=False, default="")