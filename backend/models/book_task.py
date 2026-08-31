from dataclasses import dataclass, field
from typing import List, Optional

@dataclass
class BookDownloadTask:
    title: str
    number: int
    author: Optional[str] = None
    status: str = "pending"  # pending, downloaded, converted, completed, conversion_failed, failed
    source_path: Optional[str] = None
    source_format: Optional[str] = None  # pdf | epub
    download_source: Optional[str] = None  # OceanOfPDF | Z-Library | LibGen
    docx_path: Optional[str] = None
    used_ocr: bool = False
    detected_language: Optional[str] = None
    translated: bool = False
    message: Optional[str] = None
    drive_link: Optional[str] = None
    error_message: Optional[str] = None

    @property
    def pdf_path(self) -> Optional[str]:
        return self.source_path if self.source_format == "pdf" else None

    @pdf_path.setter
    def pdf_path(self, value: Optional[str]) -> None:
        self.source_path = value
        self.source_format = "pdf" if value else self.source_format

@dataclass
class SeriesTask:
    name: str
    goodreads_link: str
    books: List[BookDownloadTask] = field(default_factory=list)
    status: str = "pending" # pending, scraping_gr, downloading, done, failed
