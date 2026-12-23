package main

// Owner keys: who may restart. The same rules as in keys.py.

import (
	"crypto/ed25519"
	"encoding/base64"
	"errors"
	"fmt"
	"os"
	"path/filepath"
)

const threshold = 2

type Trust struct {
	home string
	keys map[string]ed25519.PublicKey
}

func message(purpose string, payload object) []byte {
	return append([]byte("aibrain/1:"+purpose+"\x00"), canon(payload)...)
}

func loadTrust(home string) (*Trust, error) {
	data, err := os.ReadFile(filepath.Join(home, "trust.json"))
	if err != nil {
		return nil, fmt.Errorf("The AI Brain is not set up in %s. Run: aibrain init", home)
	}
	damaged := errors.New("The list of owner keys is damaged.")
	o, err := parse(data)
	if err != nil {
		return nil, damaged
	}
	body := child(o, "body")
	list, _ := body["keys"].([]any)
	t := &Trust{home: text(body, "home"), keys: map[string]ed25519.PublicKey{}}
	for _, x := range list {
		card, _ := x.(object)
		raw, err := base64.StdEncoding.DecodeString(text(card, "public"))
		if err != nil || len(raw) != ed25519.PublicKeySize || sha(raw)[:16] != text(card, "id") {
			return nil, damaged
		}
		t.keys[text(card, "id")] = raw
	}
	if len(t.keys) < threshold {
		return nil, errors.New("At least two different owner keys are needed.")
	}
	if _, err := t.check("trust", body, o["sigs"], len(t.keys)); err != nil {
		return nil, err
	}
	return t, nil
}

// check returns the ids of the owner keys that signed, or an error unless enough different ones did.
func (t *Trust) check(purpose string, payload object, sigs any, need int) ([]string, error) {
	good, m := map[string]bool{}, message(purpose, payload)
	list, _ := sigs.([]any)
	for _, x := range list {
		s, _ := x.(object)
		key, known := t.keys[text(s, "key")]
		raw, err := base64.StdEncoding.Strict().DecodeString(text(s, "sig"))
		if known && err == nil && len(raw) == ed25519.SignatureSize && ed25519.Verify(key, m, raw) {
			good[text(s, "key")] = true
		}
	}
	if len(good) < need {
		return nil, fmt.Errorf("Needs %d different owner keys; %d valid.", need, len(good))
	}
	ids := make([]string, 0, len(good))
	for id := range good {
		ids = append(ids, id)
	}
	sortStrings(ids)
	return ids, nil
}
