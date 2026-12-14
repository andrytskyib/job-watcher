import { HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject } from '@angular/core';
import { Observable } from 'rxjs';
import type { components, operations } from './api.types';
import { toParams } from './vacancies/profile-params';

type Schemas = components['schemas'];

export const SOURCES = ['dou', 'djinni', 'linkedin'] as const;
export const STATUSES = ['new', 'saved', 'applied', 'interview', 'rejected', 'hidden'] as const;
export type SourceKind = (typeof SOURCES)[number];
export type Status = (typeof STATUSES)[number];
export type Sort = '-score' | 'date' | '-date' | 'salary' | '-salary';
export type Tab = 'matches' | 'filtered';
export type FilterProfile = Schemas['FilterProfile'];
export type FilterName = Schemas['FilterName'];
export type FilterResult = Schemas['FilterResult'];
export type Profile = Schemas['ProfileOut'];
export type VacancyDetail = Schemas['VacancyDetail'];

type ListParams = NonNullable<
  operations['list_vacancies_api_vacancies_get']['parameters']['query']
>;
type Retired = 'include' | 'exclude' | 'exclude_companies' | 'location' | 'remote';

/** The list's params (docs/UI_DESIGN.md): profile working copy + view params, retired ones out. */
export type VacancyQuery = {
  [K in Exclude<keyof ListParams, Retired>]?: NonNullable<ListParams[K]>;
};

export interface DuplicateRef {
  id: number;
  source: string;
  url: string;
}

export type Vacancy = Schemas['VacancyOut'];

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface VacancyPage extends Page<Vacancy> {
  counts: { matches: number; filtered: number };
}

const params = (q: object) =>
  new HttpParams({ fromObject: toParams(q) as Record<string, string | string[]> });

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);

  listVacancies(q: VacancyQuery): Observable<VacancyPage> {
    return this.http.get<VacancyPage>('/api/vacancies', { params: params(q) });
  }

  /** Evaluated against the working copy in `q`; no profile params = the active profile. */
  getVacancy(id: number, q: VacancyQuery): Observable<VacancyDetail> {
    return this.http.get<VacancyDetail>(`/api/vacancies/${id}`, { params: params(q) });
  }

  updateVacancy(id: number, patch: { status?: Status; notes?: string }): Observable<Vacancy> {
    return this.http.patch<Vacancy>(`/api/vacancies/${id}`, patch);
  }

  listProfiles(): Observable<Profile[]> {
    return this.http.get<Profile[]>('/api/profiles');
  }

  createProfile(body: { name: string; profile?: FilterProfile }): Observable<Profile> {
    return this.http.post<Profile>('/api/profiles', body);
  }

  updateProfile(id: number, patch: Schemas['ProfilePatch']): Observable<Profile> {
    return this.http.patch<Profile>(`/api/profiles/${id}`, patch);
  }

  deleteProfile(id: number): Observable<void> {
    return this.http.delete<void>(`/api/profiles/${id}`);
  }
}
