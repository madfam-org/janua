import { beforeEach, describe, expect, it } from 'vitest'
import userEvent from '@testing-library/user-event'
import { render, screen } from '@/test/test-utils'
import { FloatingThemeToggle, ThemeProvider } from './theme-toggle'

/**
 * The button and the provider must share one next-themes context. When the
 * provider was loaded with require(), they did not, and clicks did nothing.
 */
describe('FloatingThemeToggle', () => {
  beforeEach(() => {
    localStorage.clear()
    document.documentElement.className = ''
  })

  it('goes System, Light, Dark, System and changes the page each time', async () => {
    const user = userEvent.setup()
    render(
      <ThemeProvider>
        <FloatingThemeToggle />
      </ThemeProvider>
    )
    const button = screen.getByRole('button', { name: /current theme: system/i })

    await user.click(button)
    expect(button).toHaveAccessibleName(/current theme: light/i)
    expect(document.documentElement).toHaveClass('light')

    await user.click(button)
    expect(button).toHaveAccessibleName(/current theme: dark/i)
    expect(document.documentElement).toHaveClass('dark')
    expect(localStorage.getItem('theme')).toBe('dark')

    await user.click(button)
    expect(button).toHaveAccessibleName(/current theme: system/i)
    expect(localStorage.getItem('theme')).toBe('system')
  })
})
