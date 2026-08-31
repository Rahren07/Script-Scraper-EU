import os
from pdf2docx import Converter
from backend.models.book_task import BookDownloadTask
from typing import List

from backend.utils.format_converter import process_book_conversions

def convert_pdf_to_docx(pdf_path: str) -> str:
    """
    Converts a PDF file to a Word Docx file.
    Returns the path to the newly created Docx file.
    """
    if not os.path.exists(pdf_path):
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")
        
    docx_path = pdf_path.replace(".pdf", ".docx")
    
    cv = Converter(pdf_path)
    cv.convert(docx_path, start=0, end=None)
    cv.close()
    
    return docx_path

def process_pdf_conversions(books: List[BookDownloadTask]):
    process_book_conversions(books)
