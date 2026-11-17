package types

import "github.com/zitadel/zitadel/internal/domain"

func (notify Notify) SendPasswordChange() error {
	args := make(map[string]interface{})
	return notify("", args, domain.PasswordChangeMessageType, true)
}
