# SPDX-License-Identifier: GPL-2.0-only
include $(TOPDIR)/rules.mk

PKG_NAME:=ax23-radio
PKG_RELEASE:=1

include $(INCLUDE_DIR)/package.mk

define Package/ax23-radio
  SECTION:=utils
  CATEGORY:=Utilities
  TITLE:=Archer AX23 v2 radio LEDs and opt-in IRQ tuning
  DEPENDS:=@TARGET_qualcommax_ipq50xx +iw
endef

define Package/ax23-radio/conffiles
/etc/config/ax23_radio
endef

define Build/Compile
endef

define Package/ax23-radio/install
	$(INSTALL_DIR) $(1)/etc/config $(1)/etc/init.d $(1)/etc/uci-defaults \
		$(1)/usr/libexec $(1)/usr/sbin \
		$(1)/etc/hotplug.d/ieee80211 $(1)/etc/hotplug.d/net
	$(INSTALL_CONF) ./files/ax23_radio.config $(1)/etc/config/ax23_radio
	$(INSTALL_BIN) ./files/ax23-radio.init $(1)/etc/init.d/ax23-radio
	$(INSTALL_BIN) ./files/99-ax23-migrate-wifi-leds $(1)/etc/uci-defaults/99-ax23-migrate-wifi-leds
	$(INSTALL_BIN) ./files/ax23-radio.hotplug $(1)/etc/hotplug.d/ieee80211/90-ax23-radio
	$(INSTALL_BIN) ./files/ax23-radio.hotplug $(1)/etc/hotplug.d/net/90-ax23-radio
	$(INSTALL_BIN) ./files/ax23-radio $(1)/usr/libexec/ax23-radio
	$(INSTALL_BIN) ./files/ax23-status $(1)/usr/sbin/ax23-status
endef

$(eval $(call BuildPackage,ax23-radio))
