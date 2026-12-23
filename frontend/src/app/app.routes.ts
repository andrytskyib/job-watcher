import { Routes } from '@angular/router';
import type { VacancyDetailPage } from './vacancy-detail/vacancy-detail.page';
import { adminGuard, authGuard, readyGuard, signedOutGuard } from './auth/auth.guards';

export const routes: Routes = [
  {
    path: 'login',
    title: 'Sign in',
    canActivate: [signedOutGuard],
    loadComponent: () => import('./auth/login.page').then((m) => m.LoginPage),
  },
  {
    path: 'invite/:token',
    title: 'Your link',
    canActivate: [readyGuard],
    loadComponent: () => import('./invite/invite.page').then((m) => m.InvitePage),
  },
  {
    // Everything else needs a session.
    path: '',
    canActivate: [authGuard],
    children: [
      { path: '', pathMatch: 'full', redirectTo: 'vacancies' },
      {
        path: 'dashboard',
        title: 'Dashboard',
        loadComponent: () => import('./dashboard/dashboard.page').then((m) => m.DashboardPage),
      },
      {
        path: 'vacancies',
        title: 'Vacancies',
        loadComponent: () => import('./vacancies/vacancies.page').then((m) => m.VacanciesPage),
      },
      {
        path: 'vacancies/:id',
        title: 'Vacancy',
        canDeactivate: [(page: VacancyDetailPage) => page.canLeave()],
        loadComponent: () =>
          import('./vacancy-detail/vacancy-detail.page').then((m) => m.VacancyDetailPage),
      },
      {
        path: 'pipeline',
        title: 'Pipeline',
        loadComponent: () => import('./pipeline/pipeline.page').then((m) => m.PipelinePage),
      },
      {
        path: 'profiles',
        title: 'Filter profiles',
        loadComponent: () => import('./profiles/profiles.page').then((m) => m.ProfilesPage),
      },
      {
        path: 'sources',
        title: 'Sources',
        loadComponent: () => import('./sources/sources.page').then((m) => m.SourcesPage),
      },
      {
        path: 'account',
        title: 'Account',
        loadComponent: () => import('./account/account.page').then((m) => m.AccountPage),
      },
      {
        path: 'admin/users',
        title: 'Users',
        canActivate: [adminGuard],
        loadComponent: () => import('./users/users.page').then((m) => m.UsersPage),
      },
      { path: '**', redirectTo: 'vacancies' },
    ],
  },
];
