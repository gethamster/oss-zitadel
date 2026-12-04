package types

import (
	"os"
	"strings"
	"testing"

	"golang.org/x/text/language"
	"sigs.k8s.io/yaml"

	"github.com/zitadel/zitadel/internal/domain"
	"github.com/zitadel/zitadel/internal/i18n"
	"github.com/zitadel/zitadel/internal/notification/templates"
)

type staticMessageText struct {
	Title      string `json:"Title"`
	PreHeader  string `json:"PreHeader"`
	Subject    string `json:"Subject"`
	Greeting   string `json:"Greeting"`
	Text       string `json:"Text"`
	ButtonText string `json:"ButtonText"`
}

func TestDefaultEnglishMessageTextsMatchStaticI18n(t *testing.T) {
	enContent, err := os.ReadFile("../static/i18n/en.yaml")
	if err != nil {
		t.Fatal(err)
	}
	var enTexts map[string]staticMessageText
	if err = yaml.Unmarshal(enContent, &enTexts); err != nil {
		t.Fatal(err)
	}

	defaultsContent, err := os.ReadFile("../../../cmd/defaults.yaml")
	if err != nil {
		t.Fatal(err)
	}
	var defaults struct {
		DefaultInstance struct {
			MessageTexts []struct {
				MessageTextType string `json:"MessageTextType"`
				Language        string `json:"Language"`
				staticMessageText
			} `json:"MessageTexts"`
		} `json:"DefaultInstance"`
	}
	if err = yaml.Unmarshal(defaultsContent, &defaults); err != nil {
		t.Fatal(err)
	}

	updatedTypes := map[string]bool{
		domain.InitCodeMessageType:                 true,
		domain.PasswordResetMessageType:            true,
		domain.VerifyEmailMessageType:              true,
		domain.DomainClaimedMessageType:            true,
		domain.PasswordChangeMessageType:           true,
		domain.VerifyEmailOTPMessageType:           true,
		domain.PasswordlessRegistrationMessageType: true,
		domain.InviteUserMessageType:               true,
	}

	checkedInDefaults := 0
	for _, entry := range defaults.DefaultInstance.MessageTexts {
		if entry.Language != "en" || !updatedTypes[entry.MessageTextType] {
			continue
		}
		checkedInDefaults++
		want, ok := enTexts[entry.MessageTextType]
		if !ok {
			t.Fatalf("missing %s in internal/notification/static/i18n/en.yaml", entry.MessageTextType)
		}
		if entry.staticMessageText != want {
			t.Errorf("cmd/defaults.yaml English %s differs from internal/notification/static/i18n/en.yaml:\ngot:  %+v\nwant: %+v",
				entry.MessageTextType, entry.staticMessageText, want)
		}
	}
	if checkedInDefaults != 5 {
		t.Fatalf("expected 5 updated English entries in cmd/defaults.yaml, found %d", checkedInDefaults)
	}
}

func TestDefaultEnglishMessageTextsRender(t *testing.T) {
	translator := i18n.NewNotificationTranslator(language.English, []language.Tag{language.English})
	args := map[string]interface{}{
		"DisplayName":        "Ada Lovelace",
		"PreferredLoginName": "ada@example.com",
		"Code":               "123456",
		"OTP":                "654321",
		"Domain":             "example.com",
		"TempUsername":       "ada@temp.example.com",
		"ApplicationName":    "Acme Workspace",
	}

	cases := []struct {
		msgType         string
		wantSubject     string
		wantTextContain []string
		wantButtonText  string
	}{
		{
			msgType:         domain.PasswordChangeMessageType,
			wantSubject:     "Password changed",
			wantTextContain: []string{"Your password was changed.", "reset your password immediately."},
			wantButtonText:  "Login",
		},
		{
			msgType:         domain.PasswordResetMessageType,
			wantSubject:     "Reset your password",
			wantTextContain: []string{"123456", "ignore this email"},
			wantButtonText:  "Reset password",
		},
		{
			msgType:         domain.InviteUserMessageType,
			wantSubject:     "You're invited to Acme Workspace",
			wantTextContain: []string{"join Acme Workspace", "ignore this email"},
			wantButtonText:  "Accept invite",
		},
		{
			msgType:         domain.VerifyEmailMessageType,
			wantSubject:     "Verify your email",
			wantTextContain: []string{"verify your email address", "123456"},
			wantButtonText:  "Verify email",
		},
		{
			msgType:         domain.InitCodeMessageType,
			wantSubject:     "Set up your account",
			wantTextContain: []string{"ada@example.com", "123456"},
			wantButtonText:  "Set up account",
		},
		{
			msgType:         domain.VerifyEmailOTPMessageType,
			wantSubject:     "Your sign-in code",
			wantTextContain: []string{"654321", "5 minutes"},
			wantButtonText:  "Sign in",
		},
		{
			msgType:         domain.PasswordlessRegistrationMessageType,
			wantSubject:     "Set up a passkey",
			wantTextContain: []string{"add a passkey to your account"},
			wantButtonText:  "Add passkey",
		},
		{
			msgType:         domain.DomainClaimedMessageType,
			wantSubject:     "Your sign-in has changed",
			wantTextContain: []string{"example.com was claimed by an organization", "ada@temp.example.com"},
			wantButtonText:  "Sign in",
		},
	}

	for _, tc := range cases {
		t.Run(tc.msgType, func(t *testing.T) {
			var data templates.TemplateData
			data.Translate(translator, tc.msgType, args, "en")

			if data.Subject != tc.wantSubject {
				t.Errorf("Subject = %q, want %q", data.Subject, tc.wantSubject)
			}
			if data.Title != tc.wantSubject {
				t.Errorf("Title = %q, want %q", data.Title, tc.wantSubject)
			}
			if data.PreHeader != tc.wantSubject {
				t.Errorf("PreHeader = %q, want %q", data.PreHeader, tc.wantSubject)
			}
			if data.Greeting != "Hello Ada Lovelace," {
				t.Errorf("Greeting = %q, want %q", data.Greeting, "Hello Ada Lovelace,")
			}
			if data.ButtonText != tc.wantButtonText {
				t.Errorf("ButtonText = %q, want %q", data.ButtonText, tc.wantButtonText)
			}
			for _, sub := range tc.wantTextContain {
				if !strings.Contains(data.Text, sub) {
					t.Errorf("Text = %q, want substring %q", data.Text, sub)
				}
			}
			if strings.Contains(strings.ToLower(data.Title+data.Subject+data.Text), "zitadel") {
				t.Errorf("unexpected product branding in %s: %+v", tc.msgType, data)
			}
		})
	}
}
