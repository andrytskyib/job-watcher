import { HttpErrorResponse, HttpClient, HttpParams } from '@angular/common/http';
import { Injectable, inject, signal } from '@angular/core';
import { Observable } from 'rxjs';
import type { components, operations } from './api.types';
import { toParams } from './vacancies/profile-params';

type Schemas = components['schemas'];

export const SOURCES = ['dou', 'djinni', 'happymonday', 'himalayas', 'jobicy', 'linkedin'] as const;
export const STATUSES = ['new', 'saved', 'applied', 'interview', 'rejected', 'hidden'] as const;
export type Status = (typeof STATUSES)[number];
export type Sort = '-score' | 'date' | '-date' | 'salary' | '-salary';
export type Tab = 'matches' | 'filtered';
export type FilterProfile = Schemas['FilterProfile'];
export type FilterResult = Schemas['FilterResult'];
export type Profile = Schemas['ProfileOut'];
export type VacancyDetail = Schemas['VacancyDetail'];
export type SourceStatus = Schemas['SourceStatusOut'];
export type ScrapeRun = Schemas['ScrapeRunOut'];
export type RunSummary = Schemas['RunSummaryOut'];
export type Summary = Schemas['Summary'];
export type Me = Schemas['MeOut'];
export type TelegramStatus = Schemas['TelegramStatus'];
export type Role = Schemas['Role'];
export type AccountUser = Schemas['UserOut'];
export type PendingInvite = Schemas['InviteOut'];
export type InviteLink = Schemas['LinkOut'];

type ListParams = NonNullable<
  operations['list_vacancies_api_vacancies_get']['parameters']['query']
>;
type Retired = 'include' | 'exclude' | 'exclude_companies' | 'location' | 'remote';

/** The list's params (docs/UI_DESIGN.md): profile working copy + view params, retired ones out. */
export type VacancyQuery = {
  [K in Exclude<keyof ListParams, Retired>]?: NonNullable<ListParams[K]>;
};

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

/** The server's reason when it refuses with a 409 (e.g. too many profiles), else `fallback`. */
export const conflictOr = (e: unknown, fallback: string): string =>
  e instanceof HttpErrorResponse && e.status === 409 ? e.error.detail : fallback;

@Injectable({ providedIn: 'root' })
export class ApiService {
  private http = inject(HttpClient);
  /** Goes up when a run ends or a source is switched: the menu's "Next run" asks again. */
  readonly schedule = signal(0);

  me(): Observable<Me> {
    return this.http.get<Me>('/api/auth/me');
  }

  login(email: string, password: string): Observable<void> {
    return this.http.post<void>('/api/auth/login', { email, password });
  }

  logout(): Observable<void> {
    return this.http.post<void>('/api/auth/logout', null);
  }

  changePassword(current_password: string, new_password: string): Observable<void> {
    return this.http.post<void>('/api/auth/password', { current_password, new_password });
  }

  lookupInvite(token: string): Observable<Schemas['InviteInfo']> {
    return this.http.post<Schemas['InviteInfo']>('/api/invites/lookup', { token });
  }

  acceptInvite(token: string, password: string): Observable<void> {
    return this.http.post<void>('/api/invites/accept', { token, password });
  }

  listUsers(): Observable<Schemas['UsersOut']> {
    return this.http.get<Schemas['UsersOut']>('/api/admin/users');
  }

  updateUser(id: number, patch: { role?: Role; is_active?: boolean }): Observable<AccountUser> {
    return this.http.patch<AccountUser>(`/api/admin/users/${id}`, patch);
  }

  resetUser(id: number): Observable<InviteLink> {
    return this.http.post<InviteLink>(`/api/admin/users/${id}/reset`, null);
  }

  createInvite(email: string, role: Role): Observable<InviteLink> {
    return this.http.post<InviteLink>('/api/admin/invites', { email, role });
  }

  renewInvite(id: number): Observable<InviteLink> {
    return this.http.post<InviteLink>(`/api/admin/invites/${id}/renew`, null);
  }

  revokeInvite(id: number): Observable<void> {
    return this.http.delete<void>(`/api/admin/invites/${id}`);
  }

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

  /** Dashboard counts: `by_status` is yours, the rest is everyone's; no profile applied. */
  summary(): Observable<Summary> {
    return this.http.get<Summary>('/api/vacancies/summary');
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

  /** The bot (never its token) and your chat. */
  telegramStatus(): Observable<TelegramStatus> {
    return this.http.get<TelegramStatus>('/api/profiles/telegram');
  }

  setTelegramChat(chat_id: number | null): Observable<TelegramStatus> {
    return this.http.put<TelegramStatus>('/api/profiles/telegram', { chat_id });
  }

  listSources(): Observable<SourceStatus[]> {
    return this.http.get<SourceStatus[]>('/api/sources');
  }

  /** Newest first. */
  listRuns(limit: number): Observable<ScrapeRun[]> {
    return this.http.get<ScrapeRun[]>('/api/runs', { params: { limit } });
  }

  /** Awaits the whole run; 409 while another run is going. */
  runSource(name: string): Observable<RunSummary> {
    return this.http.post<RunSummary>(`/api/sources/${encodeURIComponent(name)}/run`, null);
  }

  runAll(): Observable<RunSummary> {
    return this.http.post<RunSummary>('/api/runs', null);
  }

  setSourceEnabled(name: string, enabled: boolean): Observable<SourceStatus> {
    return this.http.patch<SourceStatus>(`/api/sources/${encodeURIComponent(name)}`, { enabled });
  }
}
