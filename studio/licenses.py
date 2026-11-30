from datetime import UTC, datetime

from .models import MediaAsset


class MediaLicenseValidator:
    def approve(self, asset: MediaAsset) -> None:
        if asset.license == "unknown" or not (
            asset.commercial_use and asset.edits_allowed and asset.additional_rights_cleared
        ):
            raise ValueError("상업적 이용, 편집 및 추가 권리 확인이 필요합니다.")
        if not asset.rights_holder.strip() or asset.checked_at > datetime.now(UTC):
            raise ValueError("저작권자 또는 확인 시각이 유효하지 않습니다.")
        if any(url.scheme != "https" or url.username or url.password
               for url in (asset.source_url, asset.license_url)):
            raise ValueError("HTTPS 원본과 라이선스 URL이 필요합니다.")
        cc_paths = {
            "CC0": "/publicdomain/zero/1.0",
            "CC BY": "/licenses/by/4.0",
            "Public Domain": "/publicdomain/mark/1.0",
        }
        path = cc_paths.get(asset.license)
        if path and (asset.license_url.host != "creativecommons.org"
                     or (asset.license_url.path or "").rstrip("/") != path):
            raise ValueError("라이선스 명칭과 공식 URL이 일치해야 합니다.")
