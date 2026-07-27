# Project Context

## Project name

AI Project Quality Copilot

## Purpose

Build a web platform that helps project and quality teams evaluate project documentation, identify missing quality elements, detect risks, generate evidence-based recommendations, answer questions from project documents, and produce quality reports.

## Main users

- Administrator
- Project Manager
- Quality Manager
- Project Member

## Core capabilities

1. Authentication and role-based access
2. Project and member management
3. PDF, DOCX, XLSX, and TXT document upload
4. Document versioning and processing
5. Configurable quality rules
6. Deterministic and hybrid compliance analysis
7. Global, category, and rule-level scores
8. Evidence linked to document pages, sheets, and sections
9. RAG chatbot restricted to the selected project
10. Semantic answer cache with invalidation
11. Human review of cached answers
12. PDF quality reports
13. Audit logs

## Critical principle

The deterministic quality engine calculates official compliance statuses and scores.

The LLM may retrieve evidence, explain results, and answer questions, but it must not be the only component deciding the official score.

## MVP boundaries

The first version excludes custom LLM training, advanced OCR, enterprise SSO, Confluence integration, billing, and autonomous document modification.

## Current production stage

Task 001 only: create a clean, runnable repository foundation.
