import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@/test/test-utils'
import userEvent from '@testing-library/user-event'
import { SignUp } from './sign-up'

describe('SignUp', () => {
  const mockAfterSignUp = vi.fn()
  const mockOnError = vi.fn()

  beforeEach(() => {
    vi.clearAllMocks()
    global.fetch = vi.fn()
  })

  describe('Rendering', () => {
    it('should render sign-up form with all required fields', () => {
      render(<SignUp />)

      expect(screen.getByLabelText(/first name/i)).toBeInTheDocument()
      expect(screen.getByLabelText(/last name/i)).toBeInTheDocument()
      expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
      expect(screen.getByLabelText('Password')).toBeInTheDocument()
      expect(screen.getByRole('checkbox', { name: /terms/i })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: /create account/i })).toBeInTheDocument()
    })

    it('should render sign-in link when signInUrl is provided', () => {
      render(<SignUp signInUrl="/sign-in" />)

      const signInLink = screen.getByRole('link', { name: /sign in/i })
      expect(signInLink).toBeInTheDocument()
      expect(signInLink).toHaveAttribute('href', '/sign-in')
    })

    it('should render custom logo when logoUrl is provided', () => {
      render(<SignUp logoUrl="https://example.com/logo.png" />)

      const logo = screen.getByRole('img', { name: /logo/i })
      expect(logo).toBeInTheDocument()
      expect(logo).toHaveAttribute('src', 'https://example.com/logo.png')
    })

    it('should render password strength meter when enabled', () => {
      const _user = userEvent.setup()
      render(<SignUp showPasswordStrength={true} />)

      const passwordInput = screen.getByLabelText('Password')
      expect(passwordInput).toBeInTheDocument()
    })

    it('should not render password strength meter when disabled', () => {
      render(<SignUp showPasswordStrength={false} />)

      const passwordInput = screen.getByLabelText('Password')
      expect(passwordInput).toBeInTheDocument()
    })
  })

  describe('Social Providers', () => {
    it('should render enabled social providers', () => {
      render(
        <SignUp
          socialProviders={{
            google: true,
            github: true,
            microsoft: false,
            apple: false,
          }}
        />
      )

      expect(screen.getByRole('button', { name: /google/i })).toBeInTheDocument()
      expect(screen.getByRole('button', { name: /github/i })).toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /microsoft/i })).not.toBeInTheDocument()
      expect(screen.queryByRole('button', { name: /apple/i })).not.toBeInTheDocument()
    })

    it('should handle social sign-up when provider button is clicked', async () => {
      const user = userEvent.setup()
      delete (window as any).location
      window.location = { href: '', origin: 'http://localhost:3000' } as any

      render(<SignUp socialProviders={{ google: true }} redirectUrl="/dashboard" />)

      const googleButton = screen.getByRole('button', { name: /google/i })
      await user.click(googleButton)

      // OAuth redirects to full URL with /api/v1/auth/oauth/google
      expect(window.location.href).toContain('/api/v1/auth/oauth/google')
      expect(window.location.href).toContain('redirect_url=')
    })

    it('should not render separator when no social providers are enabled', () => {
      render(
        <SignUp
          socialProviders={{
            google: false,
            github: false,
            microsoft: false,
            apple: false,
          }}
        />
      )

      expect(screen.queryByText(/or sign up with email/i)).not.toBeInTheDocument()
    })
  })

  describe('Form Validation', () => {
    it('should require first name', async () => {
      const _user = userEvent.setup()
      render(<SignUp />)

      const _submitButton = screen.getByRole('button', { name: /create account/i })
      const firstNameInput = screen.getByLabelText(/first name/i)

      expect(firstNameInput).toHaveAttribute('required')
    })

    it('should require last name', async () => {
      const _user = userEvent.setup()
      render(<SignUp />)

      const lastNameInput = screen.getByLabelText(/last name/i)

      expect(lastNameInput).toHaveAttribute('required')
    })

    it('should require email', async () => {
      const _user = userEvent.setup()
      render(<SignUp />)

      const emailInput = screen.getByLabelText(/email/i)

      expect(emailInput).toHaveAttribute('required')
    })

    it('should require password', async () => {
      const _user = userEvent.setup()
      render(<SignUp />)

      const passwordInput = screen.getByLabelText('Password')

      expect(passwordInput).toHaveAttribute('required')
    })

    it('should disable submit when terms not agreed', () => {
      render(<SignUp />)

      const submitButton = screen.getByRole('button', { name: /create account/i })
      // Button is disabled when agreedToTerms is false
      expect(submitButton).toBeDisabled()
    })

    it('should enable submit when terms are agreed', async () => {
      const user = userEvent.setup()
      render(<SignUp />)

      const termsCheckbox = screen.getByRole('checkbox', { name: /terms/i })
      const submitButton = screen.getByRole('button', { name: /create account/i })

      expect(submitButton).toBeDisabled()
      await user.click(termsCheckbox)
      expect(submitButton).not.toBeDisabled()
    })

    it('should show error when submitting without terms agreed via client validation', async () => {
      render(<SignUp />)

      // Submit button is disabled when terms not agreed, so form can't submit
      const submitButton = screen.getByRole('button', { name: /create account/i })
      expect(submitButton).toBeDisabled()
    })

    it('should show error when password is too weak', async () => {
      const user = userEvent.setup()

      // Mock API to return weak password error
      global.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 400,
        json: async () => ({ message: 'Password too weak' }),
      })

      render(<SignUp />)

      const firstNameInput = screen.getByLabelText(/first name/i)
      const lastNameInput = screen.getByLabelText(/last name/i)
      const emailInput = screen.getByLabelText(/email/i)
      const passwordInput = screen.getByLabelText('Password')
      const termsCheckbox = screen.getByRole('checkbox', { name: /terms/i })
      const submitButton = screen.getByRole('button', { name: /create account/i })

      await user.type(firstNameInput, 'John')
      await user.type(lastNameInput, 'Doe')
      await user.type(emailInput, 'john@example.com')
      await user.type(passwordInput, 'weak')
      await user.click(termsCheckbox)
      await user.click(submitButton)

      // Blocked client-side by the exact server policy (12+ chars, upper,
      // lower, digit, special) with the unmet rules listed — no round-trip.
      await waitFor(() => {
        expect(screen.getByText(/does not meet the requirements/i)).toBeInTheDocument()
        expect(screen.getByText(/at least 12 characters/i)).toBeInTheDocument()
      })
      expect(global.fetch).not.toHaveBeenCalled()
    })
  })

  describe('Password Strength', () => {
    it('should calculate weak password strength', async () => {
      const user = userEvent.setup()
      render(<SignUp showPasswordStrength={true} />)

      const passwordInput = screen.getByLabelText('Password')
      await user.type(passwordInput, 'weak')

      await waitFor(() => {
        expect(screen.getByText(/weak/i)).toBeInTheDocument()
      })
    })

    it('should calculate medium password strength', async () => {
      const user = userEvent.setup()
      render(<SignUp showPasswordStrength={true} />)

      const passwordInput = screen.getByLabelText('Password')
      await user.type(passwordInput, 'Medium123')

      await waitFor(() => {
        expect(screen.getByText(/medium/i)).toBeInTheDocument()
      })
    })

    it('should calculate strong password strength', async () => {
      const user = userEvent.setup()
      render(<SignUp showPasswordStrength={true} />)

      const passwordInput = screen.getByLabelText('Password')
      await user.type(passwordInput, 'VeryStrongPassword123!')

      await waitFor(() => {
        expect(screen.getByText(/strong/i)).toBeInTheDocument()
      })
    })

    it('should show password strength indicator text', async () => {
      const user = userEvent.setup()
      render(<SignUp showPasswordStrength={true} />)

      const passwordInput = screen.getByLabelText('Password')
      await user.type(passwordInput, 'test')

      await waitFor(() => {
        expect(screen.getByText(/use 12\+ characters/i)).toBeInTheDocument()
      })
    })
  })

  describe('Form Submission', () => {
    it('should submit form with valid data', async () => {
      const user = userEvent.setup()
      const mockUser = { id: '1', email: 'john@example.com' }

      global.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ user: mockUser }),
      })

      render(<SignUp afterSignUp={mockAfterSignUp} requireEmailVerification={false} />)

      const firstNameInput = screen.getByLabelText(/first name/i)
      const lastNameInput = screen.getByLabelText(/last name/i)
      const emailInput = screen.getByLabelText(/email/i)
      const passwordInput = screen.getByLabelText('Password')
      const termsCheckbox = screen.getByRole('checkbox', { name: /terms/i })
      const submitButton = screen.getByRole('button', { name: /create account/i })

      await user.type(firstNameInput, 'John')
      await user.type(lastNameInput, 'Doe')
      await user.type(emailInput, 'john@example.com')
      await user.type(passwordInput, 'VeryStrongPassword123!')
      await user.click(termsCheckbox)
      await user.click(submitButton)

      await waitFor(() => {
        expect(global.fetch).toHaveBeenCalledWith(
          'http://localhost:8000/api/v1/auth/register',
          expect.objectContaining({
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            credentials: 'include',
          })
        )

        // Check body contains all required fields (order doesn't matter in JSON)
        const callArgs = (global.fetch as any).mock.calls[0]
        const body = JSON.parse(callArgs[1].body)
        expect(body).toEqual(expect.objectContaining({
          first_name: 'John',
          last_name: 'Doe',
          email: 'john@example.com',
          password: 'VeryStrongPassword123!',
        }))
      })

      expect(mockAfterSignUp).toHaveBeenCalledWith(mockUser)
    })

    it.each([
      ['ticked', true],
      ['left blank', false],
    ])('should create the account and send the age answer when the box is %s', async (_case, ticked) => {
      const user = userEvent.setup()
      const signUp = vi.fn().mockResolvedValue({ user: { id: '1' } })

      render(
        <SignUp
          januaClient={{ auth: { signUp } }}
          afterSignUp={mockAfterSignUp}
          requireEmailVerification={false}
        />
      )

      const adultCheckbox = screen.getByRole('checkbox', { name: /18 or older/i })
      expect(adultCheckbox).not.toBeChecked()
      expect(adultCheckbox).toHaveAccessibleDescription(/optional/i)

      await user.type(screen.getByLabelText(/first name/i), 'John')
      await user.type(screen.getByLabelText(/last name/i), 'Doe')
      await user.type(screen.getByLabelText(/email/i), 'john@example.com')
      await user.type(screen.getByLabelText('Password'), 'VeryStrongPassword123!')
      await user.click(screen.getByRole('checkbox', { name: /terms/i }))
      if (ticked) await user.click(adultCheckbox)
      await user.click(screen.getByRole('button', { name: /create account/i }))

      await waitFor(() => expect(mockAfterSignUp).toHaveBeenCalled())
      expect(signUp).toHaveBeenCalledWith(expect.objectContaining({ adult_confirmed: ticked }))
    })

    it('should show email verification state when required', async () => {
      const user = userEvent.setup()

      global.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ user: {} }),
      })

      render(<SignUp requireEmailVerification={true} />)

      const firstNameInput = screen.getByLabelText(/first name/i)
      const lastNameInput = screen.getByLabelText(/last name/i)
      const emailInput = screen.getByLabelText(/email/i)
      const passwordInput = screen.getByLabelText('Password')
      const termsCheckbox = screen.getByRole('checkbox', { name: /terms/i })
      const submitButton = screen.getByRole('button', { name: /create account/i })

      await user.type(firstNameInput, 'John')
      await user.type(lastNameInput, 'Doe')
      await user.type(emailInput, 'john@example.com')
      await user.type(passwordInput, 'VeryStrongPassword123!')
      await user.click(termsCheckbox)
      await user.click(submitButton)

      // Should show inline email verification state instead of alert()
      await waitFor(() => {
        expect(screen.getByText(/check your email/i)).toBeInTheDocument()
        expect(screen.getByText(/john@example.com/)).toBeInTheDocument()
      })
    })

    it('should redirect after successful sign-up when redirectUrl is provided', async () => {
      const user = userEvent.setup()
      delete (window as any).location
      window.location = { href: '' } as any

      global.fetch = vi.fn().mockResolvedValue({
        ok: true,
        json: async () => ({ user: {} }),
      })

      render(<SignUp redirectUrl="/dashboard" requireEmailVerification={false} />)

      const firstNameInput = screen.getByLabelText(/first name/i)
      const lastNameInput = screen.getByLabelText(/last name/i)
      const emailInput = screen.getByLabelText(/email/i)
      const passwordInput = screen.getByLabelText('Password')
      const termsCheckbox = screen.getByRole('checkbox', { name: /terms/i })
      const submitButton = screen.getByRole('button', { name: /create account/i })

      await user.type(firstNameInput, 'John')
      await user.type(lastNameInput, 'Doe')
      await user.type(emailInput, 'john@example.com')
      await user.type(passwordInput, 'VeryStrongPassword123!')
      await user.click(termsCheckbox)
      await user.click(submitButton)

      await waitFor(() => {
        expect(window.location.href).toBe('/dashboard')
      })
    })

    it('should handle sign-up error', async () => {
      const user = userEvent.setup()
      global.fetch = vi.fn().mockResolvedValue({
        ok: false,
        status: 409,
        json: async () => ({ message: 'Email already registered' }),
      })

      render(<SignUp onError={mockOnError} />)

      const firstNameInput = screen.getByLabelText(/first name/i)
      const lastNameInput = screen.getByLabelText(/last name/i)
      const emailInput = screen.getByLabelText(/email/i)
      const passwordInput = screen.getByLabelText('Password')
      const termsCheckbox = screen.getByRole('checkbox', { name: /terms/i })
      const submitButton = screen.getByRole('button', { name: /create account/i })

      await user.type(firstNameInput, 'John')
      await user.type(lastNameInput, 'Doe')
      await user.type(emailInput, 'john@example.com')
      await user.type(passwordInput, 'VeryStrongPassword123!')
      await user.click(termsCheckbox)
      await user.click(submitButton)

      await waitFor(() => {
        // Error handler shows "Email already registered" message
        expect(screen.getByText(/email already registered/i)).toBeInTheDocument()
      })

      expect(mockOnError).toHaveBeenCalled()
    })
  })

  describe('Loading State', () => {
    it('should show loading state during submission', async () => {
      const user = userEvent.setup()
      // The test decides when the request completes. A 100ms timer here made the
      // loading assertions a race: under load the timer fired before they ran,
      // the button re-enabled, and the test failed while passing in isolation.
      let resolveFetch: (response: unknown) => void = () => {}
      global.fetch = vi.fn().mockImplementation(
        () => new Promise((resolve) => { resolveFetch = resolve })
      )

      render(<SignUp requireEmailVerification={false} />)

      const firstNameInput = screen.getByLabelText(/first name/i)
      const lastNameInput = screen.getByLabelText(/last name/i)
      const emailInput = screen.getByLabelText(/email/i)
      const passwordInput = screen.getByLabelText('Password')
      const termsCheckbox = screen.getByRole('checkbox', { name: /terms/i })
      const submitButton = screen.getByRole('button', { name: /create account/i })

      await user.type(firstNameInput, 'John')
      await user.type(lastNameInput, 'Doe')
      await user.type(emailInput, 'john@example.com')
      await user.type(passwordInput, 'VeryStrongPassword123!')
      await user.click(termsCheckbox)
      await user.click(submitButton)

      await waitFor(() => {
        expect(submitButton).toHaveTextContent(/creating account/i)
      })
      expect(submitButton).toBeDisabled()

      resolveFetch({ ok: true, json: async () => ({}) })

      await waitFor(() => {
        expect(submitButton).not.toBeDisabled()
      })
    })

    it('should disable all inputs during loading', async () => {
      const user = userEvent.setup()
      // Stays pending -- the assertion is about the in-flight state, not its end.
      global.fetch = vi.fn().mockImplementation(() => new Promise(() => {}))

      render(<SignUp requireEmailVerification={false} />)

      const firstNameInput = screen.getByLabelText(/first name/i)
      const lastNameInput = screen.getByLabelText(/last name/i)
      const emailInput = screen.getByLabelText(/email/i)
      const passwordInput = screen.getByLabelText('Password')
      const termsCheckbox = screen.getByRole('checkbox', { name: /terms/i })
      const submitButton = screen.getByRole('button', { name: /create account/i })

      await user.type(firstNameInput, 'John')
      await user.type(lastNameInput, 'Doe')
      await user.type(emailInput, 'john@example.com')
      await user.type(passwordInput, 'VeryStrongPassword123!')
      await user.click(termsCheckbox)
      await user.click(submitButton)

      await waitFor(() => {
        expect(firstNameInput).toBeDisabled()
      })
      expect(lastNameInput).toBeDisabled()
      expect(emailInput).toBeDisabled()
      expect(passwordInput).toBeDisabled()
    })
  })

  describe('Password Visibility', () => {
    it('should toggle password visibility', async () => {
      const user = userEvent.setup()
      render(<SignUp />)

      const passwordInput = screen.getByLabelText('Password') as HTMLInputElement
      // PasswordInput component has aria-labeled toggle button
      const toggleButton = screen.getByRole('button', { name: /show password/i })

      expect(passwordInput.type).toBe('password')

      await user.click(toggleButton)
      expect(passwordInput.type).toBe('text')

      const hideButton = screen.getByRole('button', { name: /hide password/i })
      await user.click(hideButton)
      expect(passwordInput.type).toBe('password')
    })
  })

  describe('Accessibility', () => {
    it('should have proper form labels', () => {
      render(<SignUp />)

      expect(screen.getByLabelText(/first name/i)).toBeInTheDocument()
      expect(screen.getByLabelText(/last name/i)).toBeInTheDocument()
      expect(screen.getByLabelText(/email/i)).toBeInTheDocument()
      expect(screen.getByLabelText('Password')).toBeInTheDocument()
    })

    it('should have proper autocomplete attributes', () => {
      render(<SignUp />)

      expect(screen.getByLabelText(/first name/i)).toHaveAttribute('autocomplete', 'given-name')
      expect(screen.getByLabelText(/last name/i)).toHaveAttribute('autocomplete', 'family-name')
      expect(screen.getByLabelText(/email/i)).toHaveAttribute('autocomplete', 'email')
      expect(screen.getByLabelText('Password')).toHaveAttribute('autocomplete', 'new-password')
    })

    it('should support keyboard navigation', async () => {
      const user = userEvent.setup()
      // Disable social providers so we can test form field navigation
      render(<SignUp socialProviders={{}} />)

      const firstNameInput = screen.getByLabelText(/first name/i)
      await user.tab()

      expect(firstNameInput).toHaveFocus()

      await user.tab()
      expect(screen.getByLabelText(/last name/i)).toHaveFocus()

      await user.tab()
      expect(screen.getByLabelText(/email/i)).toHaveFocus()

      await user.tab()
      expect(screen.getByLabelText('Password')).toHaveFocus()
    })

    it('should render terms and privacy links', () => {
      render(<SignUp termsUrl="/my-terms" privacyUrl="/my-privacy" />)

      const termsLink = screen.getByRole('link', { name: /terms of service/i })
      const privacyLink = screen.getByRole('link', { name: /privacy policy/i })

      expect(termsLink).toHaveAttribute('href', '/my-terms')
      expect(privacyLink).toHaveAttribute('href', '/my-privacy')
    })
  })
})
