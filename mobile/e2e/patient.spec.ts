import { expect, test, type Page } from '@playwright/test'

const USER = process.env.E2E_USER ?? ''
const PASS = process.env.E2E_PASS ?? ''

async function login(page: Page, id = USER, pw = PASS) {
  await page.goto('/login')
  await page.getByLabel('Email or username').fill(id)
  await page.getByLabel('Password', { exact: true }).fill(pw)
  await page.getByRole('button', { name: 'Sign in' }).click()
}

test.beforeAll(() => {
  if (!USER || !PASS) throw new Error('Set E2E_USER and E2E_PASS for a seeded test patient.')
})

test('unauthenticated users are sent to login', async ({ page }) => {
  await page.goto('/records')
  await expect(page).toHaveURL(/\/login$/)
})

test('wrong password shows the server error and stays on login', async ({ page }) => {
  await login(page, USER, 'definitely-wrong')
  await expect(page.getByRole('alert')).toContainText('Invalid email/username or password')
  await expect(page).toHaveURL(/\/login$/)
})

test('empty form is validated client-side', async ({ page }) => {
  await page.goto('/login')
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('alert')).toContainText('Please enter your email/username and password')
})

test('full patient flow: login, book, QR, cancel, records, offline, logout', async ({ page, context }) => {
  await login(page)
  await expect(page.getByRole('heading', { name: /Hello, / })).toBeVisible()

  // Book (next weekday at least 3 days out; clinic closed Sundays)
  await page.goto('/book')
  const d = new Date()
  d.setDate(d.getDate() + 4)
  if (d.getDay() === 0) d.setDate(d.getDate() + 1)
  const pad = (n: number) => String(n).padStart(2, '0')
  const dateStr = `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
  await page.getByLabel('Preferred date').fill(dateStr)
  await page.getByLabel('Service').selectOption('Cosmetic consultation')
  await page.getByLabel('Notes (optional)').fill('playwright flow')
  await page.getByRole('button', { name: 'Submit request' }).click()
  await expect(page.getByText('has been received')).toBeVisible()

  // Visible in list after server round-trip, in PENDING state
  await page.getByRole('button', { name: 'View my visits' }).click()
  await expect(page).toHaveURL(/\/appointments$/)
  const card = page.locator('.card', { hasText: 'Cosmetic' }).first()
  await expect(card).toContainText('Pending')

  // QR modal renders a canvas and closes with button and with Escape
  await card.getByRole('button', { name: 'Show QR' }).click()
  const dlg = page.getByRole('dialog', { name: 'Check-in QR code' })
  await expect(dlg.locator('canvas')).toBeVisible()
  await dlg.getByRole('button', { name: 'Close' }).click()
  await expect(dlg).toBeHidden()
  await card.getByRole('button', { name: 'Show QR' }).click()
  await page.keyboard.press('Escape')
  await expect(dlg).toBeHidden()

  // Offline: banner shows, mutating buttons disabled, nothing claims success
  await context.setOffline(true)
  await expect(page.getByRole('status').filter({ hasText: 'You are offline' })).toBeVisible()
  await expect(card.getByRole('button', { name: 'Cancel' })).toBeDisabled()
  await context.setOffline(false)
  await expect(page.getByText('You are offline')).toBeHidden()

  // Cancel: only reported after Django confirms, then the list refreshes from the server
  page.once('dialog', (x) => x.accept())
  await card.getByRole('button', { name: 'Cancel' }).click()
  await expect(page.getByText(/updated to Cancelled/)).toBeVisible()
  await expect(card).toContainText('Cancelled')

  // Records: own only
  await page.goto('/records')
  await expect(page.getByText('Routine cleaning')).toBeVisible()
  await expect(page.getByText('OTHER PATIENT SECRET')).toHaveCount(0)

  // Sign out clears access
  await page.goto('/')
  const so = page.getByRole('button', { name: 'Sign out' }).locator('visible=true').first()
  await so.click()
  await expect(page).toHaveURL(/\/login$/)
  await page.goto('/appointments')
  await expect(page).toHaveURL(/\/login$/)
})

test('bad token in storage is rejected and user is sent to login', async ({ page }) => {
  await page.goto('/login')
  await page.evaluate(() => sessionStorage.setItem('rombines.token', 'forged-token'))
  await page.goto('/records')
  await expect(page).toHaveURL(/\/login$/)
})

test('registration: mismatch shows field error; valid signup lands on dashboard', async ({ page }) => {
  const n = Date.now()
  await page.goto('/register')
  await page.getByLabel('Full legal name').fill('Reg Tester')
  await page.getByLabel('Email').fill(`reg${n}@example.com`)
  await page.getByLabel('Username').fill(`reg${n}`)
  await page.getByLabel('Password (min. 8 characters)').fill('Reg-Pass-12345!')
  await page.getByLabel('Confirm password').fill('different')
  await page.getByLabel(/I agree/).check()
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByText('Passwords do not match.')).toBeVisible()
  await page.getByLabel('Confirm password').fill('Reg-Pass-12345!')
  await page.getByRole('button', { name: 'Create account' }).click()
  await expect(page.getByRole('heading', { name: /Hello, Reg/ })).toBeVisible()
})
