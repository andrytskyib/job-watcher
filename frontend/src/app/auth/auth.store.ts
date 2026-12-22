import { HttpErrorResponse } from '@angular/common/http';
import { Injectable, computed, inject, signal } from '@angular/core';
import { MatSnackBar } from '@angular/material/snack-bar';
import { Router } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ApiService, Me } from '../api.service';
import { isSignedOutUrl } from './next';

/** Who is signed in. `/api/auth/me` runs once at startup; the guards wait for it. */
@Injectable({ providedIn: 'root' })
export class AuthStore {
  private api = inject(ApiService);
  private router = inject(Router);
  private snack = inject(MatSnackBar);

  readonly me = signal<Me | null>(null);
  readonly isAdmin = computed(() => this.me()?.role === 'admin');
  /** `error`: /me could not be read, so we don't know (a 401 means signed out: `ready`). */
  readonly state = signal<'loading' | 'ready' | 'error'>('loading');
  private startup?: Promise<void>;
  private failedUrl = '/';

  ready(): Promise<void> {
    return (this.startup ??= this.load());
  }

  /** Reads /me; on a failure other than 401 `me` keeps its value. */
  async load(): Promise<void> {
    try {
      this.me.set(await firstValueFrom(this.api.me()));
      this.state.set('ready');
    } catch (e) {
      const signedOut = e instanceof HttpErrorResponse && e.status === 401;
      if (signedOut) this.me.set(null);
      this.state.set(signedOut || this.me() ? 'ready' : 'error');
    }
  }

  /** For the guards: is there no answer from /me? The shell then shows the error with Retry;
   * the URL is kept because a refused first navigation resets the address bar to "/". */
  failed(url: string): boolean {
    if (this.state() !== 'error') return false;
    this.failedUrl = url;
    return true;
  }

  async retry(): Promise<void> {
    this.state.set('loading');
    await this.load();
    if (this.state() === 'ready') await this.router.navigateByUrl(this.failedUrl);
  }

  async signOut(): Promise<void> {
    try {
      await firstValueFrom(this.api.logout(), { defaultValue: undefined });
    } catch {
      // The session cookie is HttpOnly: only the server can end it, so don't pretend.
      this.snack.open('Could not sign out. Try again.', 'OK', { duration: 5000 });
      return;
    }
    this.me.set(null);
    await this.router.navigateByUrl('/login');
  }

  /** MU-8: one redirect even when several requests fail together. */
  expired(): void {
    if (!this.me() || isSignedOutUrl(this.router.url)) return;
    this.me.set(null);
    void this.router.navigate(['/login'], {
      queryParams: { next: this.router.url, reason: 'expired' },
      replaceUrl: true,
    });
  }

  /** 403 `admin_required`: the role changed under us; follow the new one. */
  async adminRequired(): Promise<void> {
    this.snack.open('Admins only', 'OK', { duration: 5000 });
    await this.load();
    if (this.router.url.startsWith('/admin')) await this.router.navigateByUrl('/vacancies');
  }
}
