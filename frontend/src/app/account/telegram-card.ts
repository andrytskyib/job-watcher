import { Component, inject, signal } from '@angular/core';
import { rxResource } from '@angular/core/rxjs-interop';
import { MatIconModule } from '@angular/material/icon';
import { MatSnackBar } from '@angular/material/snack-bar';
import { RouterLink } from '@angular/router';
import { firstValueFrom } from 'rxjs';
import { ApiService } from '../api.service';

/** As the server checks it: a whole number, not 0, at most 52 bits; negative for groups. */
export function parseChatId(text: string): number | null {
  const n = /^-?\d{1,16}$/.test(text.trim()) ? Number(text) : 0;
  return n && Math.abs(n) <= 2 ** 52 ? n : null;
}

/** MU-6 of docs/UI_DESIGN.md: your chat id. */
@Component({
  selector: 'app-telegram-card',
  imports: [MatIconModule, RouterLink],
  template: `
    <h2 id="telegram-h"><mat-icon aria-hidden="true">send</mat-icon>Telegram notifications</h2>
    @if (status.isLoading()) {
      <div class="bar" role="progressbar" aria-label="Loading Telegram status"><i></i></div>
    }
    @if (status.error()) {
      <p class="note err" data-icon="error" role="alert">
        Could not load the Telegram status.
        <button class="btn-t" type="button" (click)="status.reload()">Retry</button>
      </p>
    } @else if (status.hasValue()) {
      @let s = status.value();
      @if (!s.configured) {
        <p class="note warn" data-icon="warning">
          Telegram is not set up on this server, so no messages are sent. Ask your admin to set the
          bot token.
        </p>
      } @else {
        <p class="row" role="status">
          @if (s.chat_id !== null) {
            <span class="chip ok"
              ><mat-icon aria-hidden="true">check_circle</mat-icon>Connected</span
            >
            <span class="small muted">Messages go to chat {{ s.chat_id }}.</span>
          } @else {
            <span class="chip unv"><mat-icon aria-hidden="true">help</mat-icon>Not set</span>
            <span class="small muted">No messages are sent until you add your chat id.</span>
          }
        </p>
        <ol>
          <li>
            In Telegram, open
            @if (s.bot_username; as bot) {
              the bot
              <a [href]="'https://t.me/' + bot" target="_blank" rel="noreferrer">&#64;{{ bot }}</a>
            } @else {
              the bot your admin named
            }
            and press <em>Start</em>, so the bot may message you.
          </li>
          <li>
            Find your chat id: Telegram doesn't show it, but a bot such as &#64;userinfobot replies
            with it.
          </li>
          <li>Paste it below and save.</li>
        </ol>
        <form novalidate (submit)="$event.preventDefault(); save(chat.value)">
          <div class="field">
            <label for="chat-id">Chat id</label>
            <input
              #chat
              id="chat-id"
              inputmode="numeric"
              autocomplete="off"
              [value]="s.chat_id ?? ''"
              [attr.aria-invalid]="invalid() || null"
              aria-describedby="chat-hint"
            />
            @if (invalid()) {
              <span class="ferr" id="chat-hint" role="alert"
                >A chat id is a number, like 418552907 (group chats start with -).</span
              >
            } @else {
              <span class="small muted" id="chat-hint">A number; group chats start with -.</span>
            }
          </div>
          <div class="row acts">
            <button class="btn" type="submit" [disabled]="busy()">Save</button>
            @if (s.chat_id !== null) {
              <button class="btn-t" type="button" [disabled]="busy()" (click)="set(null)">
                Remove
              </button>
            }
          </div>
        </form>
      }
      <p class="small muted">
        Which profiles send a message after each run is set per profile on
        <a routerLink="/profiles">Filter profiles</a>.
      </p>
    }
  `,
  styles: `
    h2,
    p {
      margin: 0;
    }
    h2 {
      display: flex;
      align-items: center;
      gap: 8px;
      font-size: 18px;
      line-height: 24px;
      font-weight: 500;
    }
    ol {
      margin: 0;
      padding-left: 20px;
      display: flex;
      flex-direction: column;
      gap: 4px;
    }
    form {
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
    }
    .field {
      flex: 0 1 260px;
    }
    /* Level with the input, under its label. */
    .acts {
      align-self: flex-start;
      padding-top: 22px;
    }
    .row {
      display: flex;
      flex-wrap: wrap;
      align-items: center;
      gap: 8px;
    }
  `,
})
export class TelegramCard {
  private readonly api = inject(ApiService);
  private readonly snack = inject(MatSnackBar);

  protected readonly status = rxResource({ stream: () => this.api.telegramStatus() });
  protected readonly invalid = signal(false);
  protected readonly busy = signal(false);

  protected async save(text: string): Promise<void> {
    const id = parseChatId(text);
    this.invalid.set(id === null);
    if (id !== null) await this.set(id);
  }

  protected async set(id: number | null): Promise<void> {
    if (this.busy()) return;
    this.busy.set(true);
    try {
      this.status.set(await firstValueFrom(this.api.setTelegramChat(id)));
      this.invalid.set(false);
      this.snack.open(id === null ? 'Telegram chat removed.' : 'Telegram chat saved.', 'OK', {
        duration: 3000,
      });
    } catch {
      this.snack.open('Could not save the chat id', 'OK', { duration: 5000 });
    } finally {
      this.busy.set(false);
    }
  }
}
