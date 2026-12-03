//go:build !windows

package main

import "golang.org/x/oauth2"

func loadTokenCache() (*oauth2.Token, error) {
	return nil, nil
}

func saveTokenCache(*oauth2.Token) error {
	return nil
}
