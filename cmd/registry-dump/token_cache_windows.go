//go:build windows

package main

import (
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"unsafe"

	"golang.org/x/oauth2"
	"golang.org/x/sys/windows"
)

const tokenCacheEntropy = "AxolotlBucketLabs/BedrockData/oauth-token/v1"

func loadTokenCache() (*oauth2.Token, error) {
	path, err := tokenCachePath()
	if err != nil {
		return nil, err
	}

	ciphertext, err := os.ReadFile(path)
	if os.IsNotExist(err) {
		return nil, nil
	}
	if err != nil {
		return nil, fmt.Errorf("read encrypted login cache: %w", err)
	}

	plaintext, err := protectTokenData(ciphertext, false)
	if err != nil {
		return nil, fmt.Errorf("decrypt login cache for the current Windows user: %w", err)
	}
	defer clear(plaintext)

	var token oauth2.Token
	if err := json.Unmarshal(plaintext, &token); err != nil {
		return nil, fmt.Errorf("decode login cache: %w", err)
	}
	if token.RefreshToken == "" {
		return nil, fmt.Errorf("login cache does not contain a refresh token")
	}
	return &token, nil
}

func saveTokenCache(token *oauth2.Token) error {
	if token == nil || token.RefreshToken == "" {
		return fmt.Errorf("Microsoft login did not provide a refresh token")
	}

	plaintext, err := json.Marshal(token)
	if err != nil {
		return fmt.Errorf("encode login cache: %w", err)
	}
	defer clear(plaintext)

	ciphertext, err := protectTokenData(plaintext, true)
	if err != nil {
		return fmt.Errorf("encrypt login cache for the current Windows user: %w", err)
	}

	path, err := tokenCachePath()
	if err != nil {
		return err
	}
	directory := filepath.Dir(path)
	if err := os.MkdirAll(directory, 0o700); err != nil {
		return fmt.Errorf("create login cache directory: %w", err)
	}
	temporaryFile, err := os.CreateTemp(directory, "microsoft-token-*.tmp")
	if err != nil {
		return fmt.Errorf("create temporary login cache: %w", err)
	}
	temporaryPath := temporaryFile.Name()
	defer os.Remove(temporaryPath)
	if err := temporaryFile.Chmod(0o600); err != nil {
		_ = temporaryFile.Close()
		return fmt.Errorf("restrict temporary login cache permissions: %w", err)
	}
	if _, err := temporaryFile.Write(ciphertext); err != nil {
		_ = temporaryFile.Close()
		return fmt.Errorf("write encrypted login cache: %w", err)
	}
	if err := temporaryFile.Sync(); err != nil {
		_ = temporaryFile.Close()
		return fmt.Errorf("flush encrypted login cache: %w", err)
	}
	if err := temporaryFile.Close(); err != nil {
		return fmt.Errorf("close encrypted login cache: %w", err)
	}
	if err := os.Remove(path); err != nil && !os.IsNotExist(err) {
		return fmt.Errorf("replace encrypted login cache: %w", err)
	}
	if err := os.Rename(temporaryPath, path); err != nil {
		return fmt.Errorf("install encrypted login cache: %w", err)
	}
	return nil
}

func tokenCachePath() (string, error) {
	localAppData := os.Getenv("LOCALAPPDATA")
	if localAppData == "" {
		return "", fmt.Errorf("LOCALAPPDATA is not set")
	}
	return filepath.Join(localAppData, "AxolotlBucketLabs", "BedrockData", "microsoft-token.dpapi"), nil
}

func protectTokenData(data []byte, protect bool) ([]byte, error) {
	if len(data) == 0 {
		return nil, fmt.Errorf("cannot protect empty data")
	}
	input := windows.DataBlob{Size: uint32(len(data)), Data: &data[0]}
	entropyData := []byte(tokenCacheEntropy)
	entropy := windows.DataBlob{Size: uint32(len(entropyData)), Data: &entropyData[0]}
	var output windows.DataBlob

	var err error
	var description *uint16
	if protect {
		err = windows.CryptProtectData(&input, nil, &entropy, 0, nil, windows.CRYPTPROTECT_UI_FORBIDDEN, &output)
	} else {
		err = windows.CryptUnprotectData(&input, &description, &entropy, 0, nil, windows.CRYPTPROTECT_UI_FORBIDDEN, &output)
	}
	runtime.KeepAlive(data)
	runtime.KeepAlive(entropyData)
	if description != nil {
		_, _ = windows.LocalFree(windows.Handle(uintptr(unsafe.Pointer(description))))
	}
	if err != nil {
		return nil, err
	}
	if output.Data == nil || output.Size == 0 {
		return nil, fmt.Errorf("Windows data protection returned empty data")
	}
	defer windows.LocalFree(windows.Handle(uintptr(unsafe.Pointer(output.Data))))
	return append([]byte(nil), unsafe.Slice(output.Data, int(output.Size))...), nil
}
