from abc import ABC, abstractmethod
from app.schemas import AnalysisOutput, SalesContentOutput

class CompanySearchProvider(ABC):
    @abstractmethod
    def search(self, query: str) -> list[dict]: ...
    @abstractmethod
    def get_company_details(self, identifier: str) -> dict: ...

class CrawlerProvider(ABC):
    @abstractmethod
    def fetch_page(self, url: str) -> str: ...
    @abstractmethod
    def extract_company_content(self, content: str) -> dict: ...

class AIProvider(ABC):
    model: str
    @abstractmethod
    def analyze_company(self, input_data: dict) -> AnalysisOutput: ...
    @abstractmethod
    def generate_sales_content(self, input_data: dict) -> SalesContentOutput: ...

class EmailSender(ABC):
    @abstractmethod
    def validate_recipient(self, contact_point: dict) -> bool: ...
    @abstractmethod
    def send(self, message: dict) -> dict: ...

class CRMProvider(ABC):
    @abstractmethod
    def create_or_update_company(self, company: dict) -> dict: ...
    @abstractmethod
    def create_activity(self, activity: dict) -> dict: ...

class DisabledEmailSender(EmailSender):
    def validate_recipient(self, contact_point: dict) -> bool:
        return bool(contact_point.get("value"))
    def send(self, message: dict) -> dict:
        raise RuntimeError("邮件发送尚未启用：MVP 仅支持生成与人工审批草稿")

class DisabledCompanySearchProvider(CompanySearchProvider):
    def search(self, query: str) -> list[dict]:
        raise RuntimeError("企业搜索尚未启用")
    def get_company_details(self, identifier: str) -> dict:
        raise RuntimeError("企业搜索尚未启用")

class DisabledCrawlerProvider(CrawlerProvider):
    def fetch_page(self, url: str) -> str:
        raise RuntimeError("网站采集尚未启用")
    def extract_company_content(self, content: str) -> dict:
        raise RuntimeError("网站采集尚未启用")

class DisabledCRMProvider(CRMProvider):
    def create_or_update_company(self, company: dict) -> dict:
        raise RuntimeError("外部 CRM 同步尚未启用")
    def create_activity(self, activity: dict) -> dict:
        raise RuntimeError("外部 CRM 同步尚未启用")
