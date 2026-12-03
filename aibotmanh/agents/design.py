"""Normalize briefs and image output metadata for an approved future adapter."""

from dataclasses import dataclass, replace

from aibotmanh.auth import authorize

from ._inputs import check_sha256, clean, scoped_project


_SIZES = {'square': (1024, 1024), 'portrait': (1024, 1536), 'landscape': (1536, 1024)}
_FORMATS = {'png': 'image/png', 'jpeg': 'image/jpeg', 'webp': 'image/webp'}


@dataclass(frozen=True)
class Brief:
    project_id: int
    description: str
    width: int
    height: int
    media_type: str


@dataclass(frozen=True)
class ImageAsset:
    """Metadata to supply from a project-owned asset store after validating its bytes."""

    project_id: int
    asset_id: str
    content_sha256: str
    width: int
    height: int
    media_type: str


@dataclass(frozen=True)
class DesignResult:
    status: str
    brief: Brief
    reason: str
    assets: tuple[ImageAsset, ...] = ()


def prepare_design(connection, principal, project_id, description, *, layout='square', image_format='png'):
    scoped_project(connection, principal, project_id, write=True)
    layout = clean(layout, 20).lower()
    image_format = clean(image_format, 20).lower()
    if image_format == 'jpg':
        image_format = 'jpeg'
    if layout not in _SIZES or image_format not in _FORMATS:
        raise ValueError('Bố cục hoặc định dạng ảnh chưa được hỗ trợ.')
    width, height = _SIZES[layout]
    brief = Brief(project_id, clean(description, 4000), width, height, _FORMATS[image_format])
    return DesignResult('unavailable', brief, 'image_adapter_unavailable')


def validate_output(principal, brief, asset):
    """Check scoped adapter metadata; no asset exists until an adapter stores it."""
    authorize(principal, brief.project_id, write=True)
    if asset.project_id != brief.project_id:
        raise ValueError('Tài sản ảnh thuộc dự án khác.')
    check_sha256(asset.content_sha256)
    asset_id = clean(asset.asset_id, 150)
    if not asset_id.isascii() or not asset_id.replace('-', '').replace('_', '').isalnum():
        raise ValueError('Cần ID tài sản nội bộ hợp lệ.')
    if type(asset.width) is not int or type(asset.height) is not int:
        raise ValueError('Kích thước ảnh không hợp lệ.')
    if (asset.width, asset.height, asset.media_type) != (brief.width, brief.height, brief.media_type):
        raise ValueError('Kích thước hoặc định dạng ảnh khác với brief.')
    return replace(asset, asset_id=asset_id)
