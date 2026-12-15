# Migrations — 버전별 스키마 변경

TasteCard 의 스키마는 **`supabase_schema.sql` 한 파일**로 배포합니다.
Supabase SQL Editor 에서 그대로 실행할 수 있고, 여러 번 실행해도 안전합니다(idempotent).
이 폴더는 그 파일을 버전별로 추적하고, 이후 변경을 같은 방식으로 쌓기 위한 구조입니다.

## 원칙

1. `supabase_schema.sql` 은 **최신 전체 스키마**입니다. 새 프로젝트는 이것만 실행합니다.
2. 기존 프로젝트도 같은 파일을 다시 실행하면 이전 버전에서 최신으로 올라갑니다.
   (v1 → v2.3, v2.2 → v2.3 마이그레이션이 파일 안에 포함되어 있습니다.)
3. 스키마 버전은 `public.tastecard_schema_versions` 테이블에 기록됩니다.
4. 새 변경은 `migrations/v<버전>/` 에 변경 이유·SQL·검증 쿼리를 남기고,
   `supabase_schema.sql` 에도 같은 변경을 반영합니다.
5. 모든 변경은 **되돌리기 어려운 개인정보 작업**을 포함할 수 있으므로,
   적용 전 `select * from public.tastecard_schema_versions order by applied_at desc;` 로
   현재 버전을 확인합니다.

## 구조

```
migrations/
├── README.md                 # 이 문서
├── template/                 # 새 버전을 시작할 때 복사하는 틀
│   ├── README.md
│   └── change.sql
└── v2.3/
    ├── README.md             # v2.3 변경 목록·검증·되돌리기 메모
    └── verify.sql            # 적용 후 확인 쿼리
```

## 적용 순서 (기존 프로젝트)

1. 백업: Supabase → Database → Backups (또는 `pg_dump`)
2. SQL Editor 에 `supabase_schema.sql` 전체 실행
3. `migrations/v2.3/verify.sql` 실행해 결과 확인
4. Project Settings → API → **Reload schema cache**
5. 앱(`index.html`·`storage.js`·`app.js`)을 같은 버전으로 배포

> v2.3 은 `gathering_invites`·`card_contact`·`card_allergy` 테이블을 새로 만들고
> v2.2 의 `card_private`·`gatherings.invite_token`·`cards.consent_*` 를 정리합니다.
> 마이그레이션은 한 트랜잭션 안에서 실행되며, 동의 불일치는
> `tastecard_consent_migrations` 에 감사 기록을 남기고 더 제한적인 값(false)을 유지합니다.
