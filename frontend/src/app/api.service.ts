import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import type { components } from './api.types';

export const SOURCES = ['dou', 'djinni', 'linkedin'] as const;
export const STATUSES = ['new', 'saved', 'applied', 'interview', 'rejected', 'hidden'] as const;
export type SourceKind = (typeof SOURCES)[number];
export type Status = (typeof STATUSES)[number];
export type Sort = '-score' | 'date' | '-date' | 'salary' | '-salary';
export type Tab = 'matches' | 'filtered';

/** Retired view filters, still accepted by the backend (docs/UI_DESIGN.md); profile params come in #7. */
export interface VacancyFilters {
  q?: string;
  include?: string[];
  exclude?: string[];
  sources?: SourceKind[];
  remote?: boolean;
  location?: string;
  salary_min?: number;
  seniority?: string[];
  employment_type?: string[];
  status?: Status[];
  days?: number;
  exclude_companies?: string[];
  show_duplicates?: boolean;
}

export interface VacancyQuery extends VacancyFilters {
  page?: number;
  page_size?: number;
  sort?: Sort;
  tab?: Tab;
}

export interface DuplicateRef {
  id: number;
  source: SourceKind;
  url: string;
}

export interface Vacancy {
  id: number;
  source: SourceKind;
  external_id: string;
  url: string;
  title: string;
  company: string;
  location: string | null;
  work_format: 'remote' | 'hybrid' | 'office' | null;
  employment_type: string | null;
  seniority: string | null;
  salary_min: number | null;
  salary_max: number | null;
  salary_currency: string | null;
  description: string;
  tags: string[];
  published_at: string | null;
  first_seen_at: string;
  last_seen_at: string;
  status: Status;
  notes: string;
  dedupe_key: string;
  duplicates: DuplicateRef[];
  /** Evaluated against the request's working copy; null on the filtered tab. */
  score: number | null;
  match_reasons: string[];
  unverified: components['schemas']['FilterName'][];
  mismatch_reasons: string[];
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface VacancyPage extends Page<Vacancy> {
  counts: { matches: number; filtered: number };
}

/** Drops empty values so they don't end up as `?q=` in requests and URLs. */
export function compact<T extends object>(o: T): Partial<T> {
  return Object.fromEntries(
    Object.entries(o).filter(
      ([, v]) => v !== undefined && v !== null && v !== '' && !(Array.isArray(v) && !v.length),
    ),
  ) as Partial<T>;
}

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);

  listVacancies(q: VacancyQuery): Observable<VacancyPage> {
    const params = new HttpParams({ fromObject: compact(q) as Record<string, string> });
    return this.http.get<VacancyPage>('/api/vacancies', { params });
  }

  updateVacancy(id: number, patch: { status?: Status; notes?: string }): Observable<Vacancy> {
    return this.http.patch<Vacancy>(`/api/vacancies/${id}`, patch);
  }
}
