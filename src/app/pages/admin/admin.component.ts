import { ChangeDetectionStrategy, Component, OnInit, inject, signal } from '@angular/core';
import { FormsModule } from '@angular/forms';
import { RouterLink } from '@angular/router';
import { IconComponent } from '../../components';
import { TranslationKey } from '../../i18n/en';
import { I18nService } from '../../i18n/i18n.service';
import { AiBackupModelOption, AiEffort, AiImportSettings, AiModelOption, AiModelTier } from '../../models';
import { StorageService, ToastService } from '../../services';

/** /admin (adminGuard): app-wide settings for the video and photo recipe import - the Gemini
 *  model per import kind, effort, pages per photo import and imports per account per day.
 *  The AI key is never shown or edited here: it lives in backend/.env. */
@Component({
  selector: 'app-admin',
  standalone: true,
  imports: [FormsModule, RouterLink, IconComponent],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="page max-w-2xl">
      <a routerLink="/household" class="btn-ghost -ms-3"><app-icon name="arrow-left" [size]="18" /> {{ t('edit.back') }}</a>
      <h1 class="page-title mt-2">{{ t('admin.title') }}</h1>
      <p class="mt-2 text-muted">{{ t('admin.intro') }}</p>

      @if (form(); as f) {
        @if (!keyConfigured()) {
          <p class="mt-5 rounded-card bg-saffron/20 p-4 text-sm" role="status">{{ t('admin.noKey') }}</p>
        }
        <form class="card mt-6 space-y-5 p-5" (ngSubmit)="save()" data-qa="admin-ai-form">
          <h2 class="section-title">{{ t('admin.importTitle') }}</h2>
          <div>
            <label class="label" for="a-video">{{ t('admin.videoModel') }}</label>
            <select id="a-video" name="videoModel" class="select" [(ngModel)]="f.videoModel">
              @for (m of options(); track m.id) { <option [value]="m.id">{{ optionLabel(m) }}</option> }
            </select>
          </div>
          <div>
            <label class="label" for="a-watch">{{ t('admin.watchModel') }}</label>
            <select id="a-watch" name="watchModel" class="select" [(ngModel)]="f.watchModel">
              <option value="">{{ t('admin.watchOff') }}</option>
              @for (m of options(); track m.id) { <option [value]="m.id">{{ optionLabel(m) }}</option> }
            </select>
            <p class="mt-1 text-sm text-muted">{{ t('admin.watchHint') }}</p>
          </div>
          <div>
            <label class="label" for="a-photo">{{ t('admin.photoModel') }}</label>
            <select id="a-photo" name="photoModel" class="select" [(ngModel)]="f.photoModel">
              @for (m of options(); track m.id) { <option [value]="m.id">{{ optionLabel(m) }}</option> }
            </select>
          </div>
          <div>
            <label class="label" for="a-fallback">{{ t('admin.fallbackModel') }}</label>
            <select id="a-fallback" name="fallbackModel" class="select" [(ngModel)]="f.fallbackModel">
              <option value="">{{ t('admin.fallbackNone') }}</option>
              @for (m of options(); track m.id) { <option [value]="m.id">{{ optionLabel(m) }}</option> }
            </select>
            <p class="mt-1 text-sm text-muted">{{ t('admin.fallbackHint') }}</p>
          </div>
          <div>
            <label class="label" for="a-backup">{{ t('admin.backupProvider') }}</label>
            <select id="a-backup" name="backupModel" class="select" [(ngModel)]="f.backupModel">
              <option value="">{{ t('admin.backupOff') }}</option>
              @for (m of backupOptions(); track m.id) { <option [value]="m.id">{{ m.label }}</option> }
            </select>
            <p class="mt-1 text-sm text-muted">{{ t(backupKeyConfigured() ? 'admin.backupHint' : 'admin.backupNoKey') }}</p>
          </div>
          <div>
            <label class="label" for="a-effort">{{ t('admin.effort') }}</label>
            <select id="a-effort" name="effort" class="select" [(ngModel)]="f.effort">
              @for (e of efforts; track e) { <option [value]="e">{{ t(effortKeys[e]) }}</option> }
            </select>
            <p class="mt-1 text-sm text-muted">{{ t('admin.effortHint') }}</p>
          </div>
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="label" for="a-pages">{{ t('admin.maxPhotos') }}</label>
              <input id="a-pages" name="maxPhotos" type="number" min="1" max="10" class="input" [(ngModel)]="f.maxPhotos" />
            </div>
            <div>
              <label class="label" for="a-limit">{{ t('admin.dailyLimit') }}</label>
              <input id="a-limit" name="dailyLimit" type="number" min="0" max="1000" class="input" [(ngModel)]="f.dailyLimit" />
            </div>
          </div>
          <p class="text-sm text-muted">{{ t('admin.dailyLimitHint') }}</p>
          <div class="grid grid-cols-2 gap-3">
            <div>
              <label class="label" for="a-video-mb">{{ t('admin.maxVideoMb') }}</label>
              <input id="a-video-mb" name="maxVideoMb" type="number" min="1" max="200" class="input" [(ngModel)]="f.maxVideoMb" />
            </div>
            <div>
              <label class="label" for="a-video-sec">{{ t('admin.maxVideoSeconds') }}</label>
              <input id="a-video-sec" name="maxVideoSeconds" type="number" min="10" max="900" class="input" [(ngModel)]="f.maxVideoSeconds" />
            </div>
          </div>
          <div class="flex flex-wrap gap-2">
            <button type="submit" class="btn-primary" [disabled]="saving()">{{ saving() ? t('admin.saving') : t('common.save') }}</button>
            <button type="button" class="btn-ghost" (click)="resetToDefaults()">{{ t('admin.useDefaults') }}</button>
          </div>
        </form>
      } @else if (failed()) {
        <p class="mt-6 text-muted">{{ t('err.generic') }}</p>
      } @else {
        <div class="mt-6 space-y-3" aria-busy="true"><div class="skeleton h-12"></div><div class="skeleton h-12"></div><div class="skeleton h-12"></div></div>
      }
    </div>
  `,
})
export class AdminComponent implements OnInit {
  protected readonly i18n = inject(I18nService);
  protected readonly t = this.i18n.t;
  private storage = inject(StorageService);
  private toast = inject(ToastService);

  readonly efforts: AiEffort[] = ['low', 'medium', 'high'];
  readonly effortKeys: Record<AiEffort, TranslationKey> = { low: 'admin.effortLow', medium: 'admin.effortMedium', high: 'admin.effortHigh' };
  private readonly tierKeys: Record<AiModelTier, TranslationKey> = { cheapest: 'admin.tierCheapest', previous: 'admin.tierPrevious', better: 'admin.tierBetter' };
  readonly form = signal<AiImportSettings | null>(null);
  readonly options = signal<AiModelOption[]>([]);
  readonly keyConfigured = signal(true);
  readonly backupOptions = signal<AiBackupModelOption[]>([]);
  readonly backupKeyConfigured = signal(false);
  readonly saving = signal(false);
  readonly failed = signal(false);
  private defaults: AiImportSettings | null = null;

  ngOnInit(): void {
    this.storage.getAiSettings().subscribe({
      next: res => {
        this.options.set(res.modelOptions);
        this.keyConfigured.set(res.keyConfigured);
        this.backupOptions.set(res.backupModelOptions ?? []);
        this.backupKeyConfigured.set(!!res.backupKeyConfigured);
        this.defaults = res.defaults;
        this.form.set({ ...res.settings });
      },
      error: () => this.failed.set(true),
    });
  }

  optionLabel(m: AiModelOption): string {
    const key = this.tierKeys[m.tier];
    return key ? this.t('admin.modelOption', { label: m.label, note: this.t(key) }) : m.label;
  }

  resetToDefaults(): void {
    if (this.defaults) this.form.set({ ...this.defaults });
  }

  save(): void {
    const f = this.form();
    if (!f || this.saving()) return;
    this.saving.set(true);
    this.storage.updateAiSettings({
      ...f, maxPhotos: Number(f.maxPhotos), dailyLimit: Number(f.dailyLimit),
      maxVideoMb: Number(f.maxVideoMb), maxVideoSeconds: Number(f.maxVideoSeconds),
    }).subscribe({
      next: res => {
        this.saving.set(false);
        this.form.set({ ...res.settings });
        this.toast.show(this.t('admin.saved'));
      },
      error: err => {
        this.saving.set(false);
        this.toast.show(this.i18n.apiError(err, 'err.generic'), 'error');
      },
    });
  }
}
