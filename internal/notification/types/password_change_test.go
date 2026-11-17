package types

import (
	"os"
	"strings"
	"testing"

	"github.com/zitadel/zitadel/internal/domain"
	"github.com/zitadel/zitadel/internal/notification/templates"
)

func TestSendPasswordChangeWithoutLink(t *testing.T) {
	called := false
	notify := Notify(func(
		url string, args map[string]interface{}, messageType string, allowUnverified bool,
	) error {
		called = true
		if url != "" || messageType != domain.PasswordChangeMessageType || !allowUnverified {
			t.Fatalf("unexpected notification: URL=%q type=%q unverified=%v",
				url, messageType, allowUnverified)
		}
		if len(args) != 0 {
			t.Fatalf("unexpected password-change arguments: %v", args)
		}
		checkEmailAction(t, "template.html", url)
		checkEmailAction(t, "template.mjml", url)
		return nil
	})
	if err := notify.SendPasswordChange(); err != nil {
		t.Fatal(err)
	}
	if !called {
		t.Fatal("password-change notification was not delivered")
	}
}

func TestEmailAction(t *testing.T) {
	for _, filename := range []string{"template.html", "template.mjml"} {
		t.Run(filename, func(t *testing.T) {
			checkEmailAction(t, filename, "")
			checkEmailAction(t, filename, "https://accounts.example.com/recover?code=example")
		})
	}
}

func checkEmailAction(t *testing.T, filename, url string) {
	t.Helper()

	source, err := os.ReadFile("../static/templates/" + filename)
	if err != nil {
		t.Fatal(err)
	}
	data := struct {
		templates.TemplateData
		IncludeLogo bool
	}{TemplateData: templates.TemplateData{
		URL: url, Text: "Existing notification body.", ButtonText: "Existing action",
	}}
	rendered, err := templates.GetParsedTemplate(string(source), data)
	if err != nil {
		t.Fatal(err)
	}
	if !strings.Contains(rendered, data.Text) {
		t.Fatal("notification body was lost")
	}
	if url == "" {
		hasAnchor := strings.Contains(rendered, "<a ") || strings.Contains(rendered, "<mj-button ")
		if hasAnchor || strings.Contains(rendered, data.ButtonText) {
			t.Fatal("informational notification contains an action")
		}
		return
	}
	hasLink := strings.Contains(rendered, `href="`+url+`"`)
	if !hasLink || !strings.Contains(rendered, data.ButtonText) {
		t.Fatal("actionable notification lost its link or button")
	}
}
