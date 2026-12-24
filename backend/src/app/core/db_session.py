from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings

engine = create_async_engine(
    str(settings.database_url),
    echo=False,  # Đổi thành True nếu muốn log câu lệnh SQL khi debug
    pool_pre_ping=True,  # Tự động kiểm tra kết nối sống trước khi dùng
    pool_size=settings.db_pool_size,  # Số kết nối giữ sẵn trong pool
    max_overflow=settings.db_max_overflow,  # Số kết nối tối đa mở thêm khi quá tải
)

# Tạo Session Factory
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=True,
    autocommit=False,
    autoflush=False,
)
