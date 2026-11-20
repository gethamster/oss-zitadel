package types

import (
	"encoding/base64"
	"os"
	"strings"
	"testing"

	"sigs.k8s.io/yaml"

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
		checkEmailAction(t, defaultEmailTemplate(t), url)
		checkEmailAction(t, staticTemplate(t, "template.mjml"), url)
		return nil
	})
	if err := notify.SendPasswordChange(); err != nil {
		t.Fatal(err)
	}
	if !called {
		t.Fatal("password-change notification was not delivered")
	}
}

func TestDefaultEmailTemplateMatchesStaticTemplate(t *testing.T) {
	if defaultEmailTemplate(t) != staticTemplate(t, "template.html") {
		t.Fatal("DefaultInstance.EmailTemplate in cmd/defaults.yaml differs from internal/notification/static/templates/template.html")
	}
}

func TestEmailAction(t *testing.T) {
	for name, source := range map[string]string{
		"defaults.yaml": defaultEmailTemplate(t),
		"template.mjml": staticTemplate(t, "template.mjml"),
	} {
		t.Run(name, func(t *testing.T) {
			checkEmailAction(t, source, "")
			checkEmailAction(t, source, "https://accounts.example.com/recover?code=example")
		})
	}
}

// defaultEmailTemplate returns the template that setup stores for a new instance
// and that the notification worker renders: DefaultInstance.EmailTemplate in cmd/defaults.yaml.
func defaultEmailTemplate(t *testing.T) string {
	t.Helper()

	content, err := os.ReadFile("../../../cmd/defaults.yaml")
	if err != nil {
		t.Fatal(err)
	}
	var defaults struct {
		DefaultInstance struct {
			EmailTemplate string `json:"EmailTemplate"`
		} `json:"DefaultInstance"`
	}
	if err = yaml.Unmarshal(content, &defaults); err != nil {
		t.Fatal(err)
	}
	source, err := base64.StdEncoding.DecodeString(defaults.DefaultInstance.EmailTemplate)
	if err != nil {
		t.Fatal(err)
	}
	return string(source)
}

func staticTemplate(t *testing.T, filename string) string {
	t.Helper()

	source, err := os.ReadFile("../static/templates/" + filename)
	if err != nil {
		t.Fatal(err)
	}
	return string(source)
}

func checkEmailAction(t *testing.T, source, url string) {
	t.Helper()

	data := struct {
		templates.TemplateData
		IncludeLogo bool
	}{TemplateData: templates.TemplateData{
		URL: url, Text: "Existing notification body.", ButtonText: "Existing action",
	}}
	rendered, err := templates.GetParsedTemplate(source, data)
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
