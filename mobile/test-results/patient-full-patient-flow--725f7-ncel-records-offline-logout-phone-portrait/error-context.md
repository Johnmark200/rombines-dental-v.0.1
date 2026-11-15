# Instructions

- Following Playwright test failed.
- Explain why, be concise, respect Playwright best practices.
- Provide a snippet of code with the fix, if possible.

# Test info

- Name: patient.spec.ts >> full patient flow: login, book, QR, cancel, records, offline, logout
- Location: e2e\patient.spec.ts:34:1

# Error details

```
Error: expect(locator).toBeVisible() failed

Locator: getByText('Routine cleaning')
Expected: visible
Timeout: 5000ms
Error: element(s) not found

Call log:
  - Expect "toBeVisible" getByText('Routine cleaning') with timeout 5000ms
  - waiting for getByText('Routine cleaning')

```

```yaml
- main:
  - img "Rombines"
  - text: Rombines Dental Clinic Care & Queue
  - link "📞 Call":
    - /url: tel:09654851397
  - heading "Dental records" [level=1]
  - heading "Oral Prophylaxis - Preventive care & Routine checkup" [level=3]
  - text: Completed
  - paragraph: "Oral Prophylaxis / Cleaning · 10/20/2026 · Dr. dentist · Tooth #35"
  - paragraph: dada
  - strong: Treatment plan
  - paragraph: adada
  - heading "Clinical Consultation & Examination - General inquiry" [level=3]
  - text: Completed
  - paragraph: "Clinical Consultation · 10/20/2026 · Dr. dentist · Tooth #27"
  - paragraph: ssf
  - strong: Treatment plan
  - paragraph: sfsfs
  - heading "Oral Prophylaxis - Preventive care & Routine checkup" [level=3]
  - text: Completed
  - paragraph: "Oral Prophylaxis / Cleaning · 10/20/2026 · Dr. dentist · Tooth #35, #37"
  - paragraph: dasdsd
  - strong: Treatment plan
  - paragraph: adsd
  - heading "Clinical Consultation & Examination - Cosmetic consultation" [level=3]
  - text: Completed
  - paragraph: "Clinical Consultation · 10/20/2026 · Dr. dentist · Tooth #36"
  - paragraph: sfdfsdfds
  - strong: Treatment plan
  - paragraph: sfdsfsd
  - heading "Clinical Consultation & Examination - General inquiry" [level=3]
  - text: Completed
  - paragraph: "Clinical Consultation · 10/20/2026 · Dr. dentist · Tooth #26"
  - paragraph: sdfdfsf
  - strong: Treatment plan
  - paragraph: afsfsa
  - heading "Restoration - Restorative dentistry (Fillings/Crowns)" [level=3]
  - text: Completed
  - paragraph: "Restoration / Filling / Crown · 10/20/2026 · Dr. dentist · Tooth #38"
  - paragraph: sfsdfasfdsf
  - strong: Treatment plan
  - paragraph: asffs
  - heading "Restoration - Restorative dentistry (Fillings/Crowns)" [level=3]
  - text: Completed
  - paragraph: "Restoration / Filling / Crown · 10/20/2026 · Dr. dentist · Tooth #36, #38"
  - paragraph: afr
  - strong: Treatment plan
  - paragraph: dttrdgd
  - heading "sstg" [level=3]
  - text: Completed
  - paragraph: "Oral Prophylaxis / Cleaning · 10/19/2026 · Dr. dentist · Tooth #31"
  - paragraph: dsdgsdgsg
  - strong: Treatment plan
  - paragraph: sdsdg
  - heading "ewdsdgsd" [level=3]
  - text: Completed
  - paragraph: "Oral Prophylaxis / Cleaning · 10/19/2026 · Dr. dentist · Tooth #22, #43"
  - paragraph: fwegwtwet
  - strong: Treatment plan
  - paragraph: wwtw
  - heading "sdasf" [level=3]
  - text: Completed
  - paragraph: "Oral Prophylaxis / Cleaning · 10/19/2026 · Dr. dentist · Tooth #37, #38"
  - paragraph: dasdsaasf
  - strong: Treatment plan
  - paragraph: asfasf
  - heading "fadfadfaf" [level=3]
  - text: Completed
  - paragraph: "Dental Procedure · 10/19/2026 · Dr. dentist · Tooth #14, #34"
  - paragraph: fsakfa;fsk
  - strong: Treatment plan
  - paragraph: asfasf
- navigation "Main navigation":
  - link "Home":
    - /url: /
  - link "Visits":
    - /url: /appointments
  - link "Book":
    - /url: /book
  - link "Records":
    - /url: /records
  - button "Sign out"
```

# Test source

```ts
  1   | import { expect, test, type Page } from '@playwright/test'
  2   | 
  3   | const USER = process.env.E2E_USER ?? ''
  4   | const PASS = process.env.E2E_PASS ?? ''
  5   | 
  6   | async function login(page: Page, id = USER, pw = PASS) {
  7   |   await page.goto('/login')
  8   |   await page.getByLabel('Email or username').fill(id)
  9   |   await page.getByLabel('Password', { exact: true }).fill(pw)
  10  |   await page.getByRole('button', { name: 'Sign in' }).click()
  11  | }
  12  | 
  13  | test.beforeAll(() => {
  14  |   if (!USER || !PASS) throw new Error('Set E2E_USER and E2E_PASS for a seeded test patient.')
  15  | })
  16  | 
  17  | test('unauthenticated users are sent to login', async ({ page }) => {
  18  |   await page.goto('/records')
  19  |   await expect(page).toHaveURL(/\/login$/)
  20  | })
  21  | 
  22  | test('wrong password shows the server error and stays on login', async ({ page }) => {
  23  |   await login(page, USER, 'definitely-wrong')
  24  |   await expect(page.getByRole('alert')).toContainText('Invalid email/username or password')
  25  |   await expect(page).toHaveURL(/\/login$/)
  26  | })
  27  | 
  28  | test('empty form is validated client-side', async ({ page }) => {
  29  |   await page.goto('/login')
  30  |   await page.getByRole('button', { name: 'Sign in' }).click()
  31  |   await expect(page.getByRole('alert')).toContainText('Please enter your email/username and password')
  32  | })
  33  | 
  34  | test('full patient flow: login, book, QR, cancel, records, offline, logout', async ({ page, context }) => {
  35  |   await login(page)
  36  |   await expect(page.getByRole('heading', { name: /Hello, / })).toBeVisible()
  37  | 
  38  |   // Book (next weekday at least 3 days out; clinic closed Sundays)
  39  |   await page.goto('/book')
  40  |   const d = new Date()
  41  |   d.setDate(d.getDate() + 4)
  42  |   if (d.getDay() === 0) d.setDate(d.getDate() + 1)
  43  |   const pad = (n: number) => String(n).padStart(2, '0')
  44  |   const dateStr = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  45  |   await page.getByLabel('Preferred date').fill(dateStr)
  46  |   await page.getByLabel('Service').selectOption('Cosmetic consultation')
  47  |   await page.getByLabel('Notes (optional)').fill('playwright flow')
  48  |   await page.getByRole('button', { name: 'Submit request' }).click()
  49  |   await expect(page.getByText('has been received')).toBeVisible()
  50  | 
  51  |   // Visible in list after server round-trip, in PENDING state
  52  |   await page.getByRole('button', { name: 'View my visits' }).click()
  53  |   await expect(page).toHaveURL(/\/appointments$/)
  54  |   const card = page.locator('.card', { hasText: 'Cosmetic' }).first()
  55  |   await expect(card).toContainText('Pending')
  56  | 
  57  |   // QR modal renders a canvas and closes with button and with Escape
  58  |   await card.getByRole('button', { name: 'Show QR' }).click()
  59  |   const dlg = page.getByRole('dialog', { name: 'Check-in QR code' })
  60  |   await expect(dlg.locator('canvas')).toBeVisible()
  61  |   await dlg.getByRole('button', { name: 'Close' }).click()
  62  |   await expect(dlg).toBeHidden()
  63  |   await card.getByRole('button', { name: 'Show QR' }).click()
  64  |   await page.keyboard.press('Escape')
  65  |   await expect(dlg).toBeHidden()
  66  | 
  67  |   // Offline: banner shows, mutating buttons disabled, nothing claims success
  68  |   await context.setOffline(true)
  69  |   await expect(page.getByRole('status').filter({ hasText: 'You are offline' })).toBeVisible()
  70  |   await expect(card.getByRole('button', { name: 'Cancel' })).toBeDisabled()
  71  |   await context.setOffline(false)
  72  |   await expect(page.getByText('You are offline')).toBeHidden()
  73  | 
  74  |   // Cancel: only reported after Django confirms, then the list refreshes from the server
  75  |   page.once('dialog', (x) => x.accept())
  76  |   await card.getByRole('button', { name: 'Cancel' }).click()
  77  |   await expect(page.getByText(/updated to Cancelled/)).toBeVisible()
  78  |   await expect(card).toContainText('Cancelled')
  79  | 
  80  |   // Records: own only
  81  |   await page.goto('/records')
> 82  |   await expect(page.getByText('Routine cleaning')).toBeVisible()
      |                                                    ^ Error: expect(locator).toBeVisible() failed
  83  |   await expect(page.getByText('OTHER PATIENT SECRET')).toHaveCount(0)
  84  | 
  85  |   // Sign out clears access
  86  |   await page.goto('/')
  87  |   const so = page.getByRole('button', { name: 'Sign out' }).locator('visible=true').first()
  88  |   await so.click()
  89  |   await expect(page).toHaveURL(/\/login$/)
  90  |   await page.goto('/appointments')
  91  |   await expect(page).toHaveURL(/\/login$/)
  92  | })
  93  | 
  94  | test('bad token in storage is rejected and user is sent to login', async ({ page }) => {
  95  |   await page.goto('/login')
  96  |   await page.evaluate(() => sessionStorage.setItem('rombines.token', 'forged-token'))
  97  |   await page.goto('/records')
  98  |   await expect(page).toHaveURL(/\/login$/)
  99  | })
  100 | 
  101 | test('registration: mismatch shows field error; valid signup lands on dashboard', async ({ page }) => {
  102 |   const n = Date.now()
  103 |   await page.goto('/register')
  104 |   await page.getByLabel('Full legal name').fill('Reg Tester')
  105 |   await page.getByLabel('Email').fill(`reg${n}@example.com`)
  106 |   await page.getByLabel('Username').fill(`reg${n}`)
  107 |   await page.getByLabel('Password (min. 8 characters)').fill('Reg-Pass-12345!')
  108 |   await page.getByLabel('Confirm password').fill('different')
  109 |   await page.getByLabel(/I agree/).check()
  110 |   await page.getByRole('button', { name: 'Create account' }).click()
  111 |   await expect(page.getByText('Passwords do not match.')).toBeVisible()
  112 |   await page.getByLabel('Confirm password').fill('Reg-Pass-12345!')
  113 |   await page.getByRole('button', { name: 'Create account' }).click()
  114 |   await expect(page.getByRole('heading', { name: /Hello, Reg/ })).toBeVisible()
  115 | })
  116 | 
```