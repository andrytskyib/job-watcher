import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';

export const SOURCES = ['dou', 'djinni', 'linkedin'] as const;
export const STATUSES = ['new', 'saved', 'applied', 'interview', 'rejected', 'hidden'] as const;
export type SourceKind = (typeof SOURCES)[number];
export type Status = (typeof STATUSES)[number];
export type Sort = 'date' | '-date' | 'salary' | '-salary';

/** Mirrors backend `VacancyFilters`; also stored as SavedFilter.criteria. */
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
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface SavedFilter {
  id: number;
  name: string;
  criteria: VacancyFilters;
  notify: boolean;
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

  listVacancies(q: VacancyQuery): Observable<Page<Vacancy>> {
    const params = new HttpParams({ fromObject: compact(q) as Record<string, string> });
    return this.http.get<Page<Vacancy>>('/api/vacancies', { params });
  }

  updateVacancy(id: number, patch: { status?: Status; notes?: string }): Observable<Vacancy> {
    return this.http.patch<Vacancy>(`/api/vacancies/${id}`, patch);
  }

  listFilters(): Observable<SavedFilter[]> {
    return this.http.get<SavedFilter[]>('/api/filters');
  }

  createFilter(f: Omit<SavedFilter, 'id'>): Observable<SavedFilter> {
    return this.http.post<SavedFilter>('/api/filters', f);
  }

  deleteFilter(id: number): Observable<void> {
    return this.http.delete<void>(`/api/filters/${id}`);
  }
}
